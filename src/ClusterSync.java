import com.hazelcast.client.HazelcastClient;
import com.hazelcast.client.config.ClientConfig;
import com.hazelcast.core.Hazelcast;
import com.hazelcast.core.HazelcastInstance;
import com.hazelcast.map.IMap;
import java.io.*;
import java.net.*;

// cluster sync, cinco processos que recebem os pedidos e cuidam dos locks
public class ClusterSync {
    static final String ENDERECOS = "127.0.0.1:5701,127.0.0.1:5702,127.0.0.1:5703,127.0.0.1:5704,127.0.0.1:5705";

    static HazelcastInstance sync;    // cluster dos locks, aqui e membro
    static HazelcastInstance store;   // cluster dos dados, aqui e so cliente

    // conexao com o observador, ele so conta quem esta dentro de cada r
    static Socket observador;
    static PrintWriter aviso;
    static BufferedReader confirmacao;

    // so pro teste que para entre as duas escritas
    static final boolean INTERROMPER_PAR = "1".equals(System.getenv("INTERROMPER_PAR"));
    static boolean par_interrompido;

    // funcao que inicia o sync, conecta nos dois clusters e espera o cliente
    static void iniciar_sync(int id) throws IOException {
        // entra no cluster dos locks, o cp subsystem usa os 5 membros
        var config = ClusterStore.criar_configuracao("tp3-sync", 5700 + id, ENDERECOS);
        config.getCPSubsystemConfig().setCPMemberCount(5);
        sync = Hazelcast.newHazelcastInstance(config);

        // conecta no cluster dos dados
        ClientConfig cliente = new ClientConfig();
        cliente.setClusterName("tp3-store");
        cliente.getNetworkConfig().addAddress(ClusterStore.ENDERECOS.split(","));
        // se faltar a confirmacao de um backup da erro, nao finge que deu certo
        cliente.setProperty("hazelcast.client.operation.fail.on.indeterminate.state", "true");
        store = HazelcastClient.newHazelcastClient(cliente);
        conectar_observador();

        // porta 6001 a 6005, atende um pedido por vez
        try (ServerSocket servidor = new ServerSocket(6000 + id, 10, InetAddress.getByName("127.0.0.1"))) {
            System.out.println("SERVIDOR_PRONTO id=" + id);
            while (true) {
                try (Socket socket = servidor.accept()) {
                    atender_cliente(socket, id);
                } catch (IOException | RuntimeException erro) {
                    // fecha a conexao sem committed, ai o cliente manda de novo
                    System.err.println("ERRO " + erro);
                }
            }
        }
    }

    // funcao que atende um pedido, pode vir sem r, com um r ou com dois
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
            // dois rs, o cliente escolheu
            int numero_a = Integer.parseInt(partes[2].substring(1));
            int numero_b = Integer.parseInt(partes[3].substring(1));
            if (numero_a == numero_b) {
                saida.println("ERROR par_invalido");
                return;
            }
            escrever_par(pedido, numero_a, numero_b);
        } else if (partes.length == 3) {
            // um r, o cliente escolheu
            escrever_pedido(pedido, partes[2]);
        } else {
            // caso normal, o sync decide o r
            escrever_pedido(pedido, buscar_recurso(pedido));
        }

        // so chega aqui se gravou tudo e ja soltou os locks
        saida.println("COMMITTED " + pedido);
    }

    // funcao que decide o r pelo numero do pedido, ex: 1-5 vai pro r5
    // a conta e fixa pro reenvio cair sempre no mesmo r
    static String buscar_recurso(String pedido) {
        String[] partes = pedido.split("-");
        int cliente = Integer.parseInt(partes[0]);
        int sequencia = Integer.parseInt(partes[1]);
        int numero = (cliente + sequencia - 2) % ClusterStore.TOTAL_R + 1;
        return "R" + numero;
    }

    // funcao que grava em um r com o lock dele
    static void escrever_pedido(String pedido, String recurso) {
        var lock = sync.getCPSubsystem().getLock(recurso);
        long senha = lock.lockAndGetFence();    // espera a vez
        try {
            avisar_observador("BEGIN", recurso, pedido);
            gravar_recurso(pedido, recurso, senha);
        } finally {
            avisar_observador("END", recurso, pedido);   // avisa antes de soltar
            lock.unlock();                      // solta mesmo se der erro
        }
    }

    // funcao que grava em dois rs, pega sempre o lock do menor primeiro pra nao dar deadlock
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
            avisar_observador("BEGIN", primeiro, pedido);
            long senha_segundo = lock_segundo.lockAndGetFence();
            try {
                System.out.println("LOCK_PAR " + pedido + " " + segundo);
                avisar_observador("BEGIN", segundo, pedido);
                // ja tem os dois locks, grava nos dois
                gravar_recurso(pedido, primeiro, senha_primeiro);
                interromper_par(pedido, primeiro);
                gravar_recurso(pedido, segundo, senha_segundo);
            } finally {
                avisar_observador("END", segundo, pedido);
                lock_segundo.unlock();
            }
        } finally {
            avisar_observador("END", primeiro, pedido);
            lock_primeiro.unlock();
        }
    }

    // funcao que manda o store gravar, ja tem que estar com o lock
    static void gravar_recurso(String pedido, String recurso, long senha) {
        IMap<String, String> mapa = store.getMap("recursos");
        var particao = store.getPartitionService().getPartition(recurso);
        System.out.println("ACQUIRE " + recurso + " " + pedido + " fence=" + senha
            + " dono=" + particao.getOwner());

        // manda a operacao pro dono do r e espera os backups
        int versao = mapa.executeOnKey(recurso, new Atualizacao(pedido, false));
        System.out.println("GRAVADO " + pedido + " versao=" + versao);
    }

    // funcao que conecta no observador, sem ele o sync funciona normal
    static void conectar_observador() {
        if ("0".equals(System.getenv("OBSERVADOR"))) return;
        try {
            observador = new Socket("127.0.0.1", Observador.PORTA);
            aviso = new PrintWriter(observador.getOutputStream(), true);
            confirmacao = new BufferedReader(new InputStreamReader(observador.getInputStream()));
            System.out.println("OBSERVADOR_CONECTADO");
        } catch (IOException erro) {
            System.out.println("SEM_OBSERVADOR " + erro.getMessage());
        }
    }

    // funcao que avisa o observador e espera o ok antes de seguir
    // esperar o ok garante que o end chega antes de outro sync pegar o lock
    static void avisar_observador(String evento, String recurso, String pedido) {
        if (aviso == null) return;
        try {
            aviso.println(evento + " " + recurso + " " + pedido);
            if (confirmacao.readLine() == null) throw new IOException("observador fechou");
        } catch (IOException erro) {
            System.out.println("SEM_OBSERVADOR " + erro.getMessage());
            aviso = null;
        }
    }

    // funcao do teste, para uma vez so entre as duas escritas
    static void interromper_par(String pedido, String gravado) throws IOException {
        if (INTERROMPER_PAR && !par_interrompido && pedido.equals(Atualizacao.PEDIDO_DO_TESTE)) {
            par_interrompido = true;
            System.out.println("PAR_INTERROMPIDO " + pedido + " apos=" + gravado);
            throw new IOException("Interrupcao controlada entre escritas");
        }
    }
}
