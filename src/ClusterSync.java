import com.hazelcast.client.HazelcastClient;
import com.hazelcast.client.config.ClientConfig;
import com.hazelcast.core.Hazelcast;
import com.hazelcast.core.HazelcastInstance;
import com.hazelcast.map.IMap;
import java.io.*;
import java.net.*;

// Cluster Sync: cinco processos que recebem os pedidos e controlam os locks
// Para cada pedido: pega o lock do R, grava no Store, solta o lock e responde COMMITTED
public class ClusterSync {
    static final String ENDERECOS = "127.0.0.1:5701,127.0.0.1:5702,127.0.0.1:5703,127.0.0.1:5704,127.0.0.1:5705";

    static HazelcastInstance sync;    // cluster dos locks, este processo e membro
    static HazelcastInstance store;   // cluster dos dados, este processo e so cliente

    // usados apenas no teste que para entre as duas escritas
    static final boolean INTERROMPER_PAR = "1".equals(System.getenv("INTERROMPER_PAR"));
    static boolean par_interrompido;

    // Funcao que inicia o Sync, conecta nos dois clusters e atende o cliente
    static void iniciar_sync(int id) throws IOException {
        // entra no cluster dos locks, com os cinco membros no CP Subsystem
        var config = ClusterStore.criar_configuracao("tp3-sync", 5700 + id, ENDERECOS);
        config.getCPSubsystemConfig().setCPMemberCount(5);
        sync = Hazelcast.newHazelcastInstance(config);

        // conecta no cluster dos dados
        ClientConfig cliente = new ClientConfig();
        cliente.setClusterName("tp3-store");
        cliente.getNetworkConfig().addAddress(ClusterStore.ENDERECOS.split(","));
        // se faltar a confirmacao de um backup, da erro em vez de fingir que deu certo
        cliente.setProperty("hazelcast.client.operation.fail.on.indeterminate.state", "true");
        store = HazelcastClient.newHazelcastClient(cliente);

        // espera o cliente na porta 6001 a 6005 e atende um pedido por vez
        try (ServerSocket servidor = new ServerSocket(6000 + id, 10, InetAddress.getByName("127.0.0.1"))) {
            System.out.println("SERVIDOR_PRONTO id=" + id);
            while (true) {
                try (Socket socket = servidor.accept()) {
                    atender_cliente(socket, id);
                } catch (IOException | RuntimeException erro) {
                    // fecha a conexao sem COMMITTED e o cliente reenvia o mesmo pedido
                    System.err.println("ERRO " + erro);
                }
            }
        }
    }

    // Funcao que atende um pedido do cliente
    // Mensagens aceitas: "WRITE 1-5", "WRITE 1-5 R1" e "WRITE 1-5 R1 R2"
    static void atender_cliente(Socket socket, int id) throws IOException {
        var entrada = new BufferedReader(new InputStreamReader(socket.getInputStream()));
        var saida = new PrintWriter(socket.getOutputStream(), true);
        String mensagem = entrada.readLine();
        if (mensagem == null || !mensagem.matches("WRITE (" + id + ")-[1-9][0-9]?( R[1-5]){0,2}")) {
            saida.println("ERROR pedido_invalido");
            return;
        }

        String[] partes = mensagem.split(" ");
        String pedido = partes[1];
        if (partes.length == 4) {
            // dois Rs, escolhidos pelo cliente
            int numero_a = Integer.parseInt(partes[2].substring(1));
            int numero_b = Integer.parseInt(partes[3].substring(1));
            if (numero_a == numero_b) {
                saida.println("ERROR par_invalido");
                return;
            }
            escrever_par(pedido, numero_a, numero_b);
        } else if (partes.length == 3) {
            // um R, escolhido pelo cliente
            escrever_pedido(pedido, partes[2]);
        } else {
            // caso normal: o Sync decide o R
            escrever_pedido(pedido, buscar_recurso(pedido));
        }

        // so chega aqui se tudo foi gravado e os locks ja foram soltos
        saida.println("COMMITTED " + pedido);
    }

    // Funcao que decide o R pelo numero do pedido
    // A conta e fixa para o reenvio cair sempre no mesmo R, ex.: "1-5" -> R5
    static String buscar_recurso(String pedido) {
        String[] partes = pedido.split("-");
        int cliente = Integer.parseInt(partes[0]);
        int sequencia = Integer.parseInt(partes[1]);
        int numero = (cliente + sequencia - 2) % ClusterStore.TOTAL_R + 1;
        return "R" + numero;
    }

    // Funcao que grava em um R protegido pelo lock dele
    static void escrever_pedido(String pedido, String recurso) {
        var lock = sync.getCPSubsystem().getLock(recurso);
        long senha = lock.lockAndGetFence();    // espera a vez
        try {
            gravar_recurso(pedido, recurso, senha);
        } finally {
            lock.unlock();                      // solta mesmo se der erro
        }
    }

    // Funcao que grava em dois Rs sem risco de deadlock
    // Todos pegam primeiro o lock de menor numero, nao importa a ordem do pedido
    static void escrever_par(String pedido, int numero_a, int numero_b) throws IOException {
        String primeiro = "R" + Math.min(numero_a, numero_b);
        String segundo = "R" + Math.max(numero_a, numero_b);
        var lock_primeiro = sync.getCPSubsystem().getLock(primeiro);
        var lock_segundo = sync.getCPSubsystem().getLock(segundo);
        System.out.println("PAR " + pedido + " R" + numero_a + " R" + numero_b
            + " ordem=" + primeiro + "," + segundo);

        long senha_primeiro = lock_primeiro.lockAndGetFence();
        try {
            System.out.println("LOCK_PAR " + pedido + " " + primeiro);
            long senha_segundo = lock_segundo.lockAndGetFence();
            try {
                System.out.println("LOCK_PAR " + pedido + " " + segundo);
                // com os dois locks na mao, grava nos dois Rs
                gravar_recurso(pedido, primeiro, senha_primeiro);
                interromper_par(pedido, primeiro);
                gravar_recurso(pedido, segundo, senha_segundo);
            } finally {
                lock_segundo.unlock();
            }
        } finally {
            lock_primeiro.unlock();
        }
    }

    // Funcao que manda o Store gravar, quem chama ja esta com o lock do R
    static void gravar_recurso(String pedido, String recurso, long senha) {
        IMap<String, String> mapa = store.getMap("recursos");
        var particao = store.getPartitionService().getPartition(recurso);
        System.out.println("ACQUIRE " + recurso + " " + pedido + " fence=" + senha
            + " dono=" + particao.getOwner());

        // envia a operacao ao dono do R e espera os backups sincronos
        int versao = mapa.executeOnKey(recurso, new Atualizacao(pedido, false));
        System.out.println("GRAVADO " + pedido + " versao=" + versao);
    }

    // Funcao de teste que para uma unica vez entre as duas escritas do par
    static void interromper_par(String pedido, String gravado) throws IOException {
        if (INTERROMPER_PAR && !par_interrompido && pedido.equals(Atualizacao.PEDIDO_DO_TESTE)) {
            par_interrompido = true;
            System.out.println("PAR_INTERROMPIDO " + pedido + " apos=" + gravado);
            throw new IOException("Interrupcao controlada entre escritas");
        }
    }
}
