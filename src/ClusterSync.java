import com.hazelcast.client.HazelcastClient;
import com.hazelcast.client.config.ClientConfig;
import com.hazelcast.core.Hazelcast;
import com.hazelcast.core.HazelcastInstance;
import com.hazelcast.map.IMap;
import java.io.*;
import java.net.*;

public class ClusterSync {
    static final String ENDERECOS = "127.0.0.1:5701,127.0.0.1:5702,127.0.0.1:5703,127.0.0.1:5704,127.0.0.1:5705";
    static final boolean INTERROMPER_PAR = "1".equals(System.getenv("INTERROMPER_PAR"));
    static boolean par_interrompido;
    static HazelcastInstance sync;
    static HazelcastInstance store;

    // Funcao que escolhe o mesmo recurso em todas as tentativas
    static String buscar_recurso(String pedido) {
        String[] partes = pedido.split("-");
        int cliente = Integer.parseInt(partes[0]);
        int sequencia = Integer.parseInt(partes[1]);
        int numero = (cliente + sequencia - 2) % ClusterStore.TOTAL_R + 1;
        return "R" + numero;
    }

    // Funcao que protege a escrita com o lock do TP2
    static void escrever_pedido(String pedido, String recurso) {
        var lock = sync.getCPSubsystem().getLock(recurso);
        long senha = lock.lockAndGetFence();
        try {
            gravar_recurso(pedido, recurso, senha);
        } finally {
            lock.unlock();
        }
    }

    // Funcao que grava uma chave enquanto o chamador segura seu lock
    static void gravar_recurso(String pedido, String recurso, long senha) {
        IMap<String, String> mapa = store.getMap("recursos");
        var particao = store.getPartitionService().getPartition(recurso);
        System.out.println("ACQUIRE " + recurso + " " + pedido + " fence=" + senha
            + " dono=" + particao.getOwner());
        Atualizacao escrita = new Atualizacao(pedido, false);
        int versao = mapa.executeOnKey(recurso, escrita);
        System.out.println("GRAVADO " + pedido + " versao=" + versao);
    }

    // Funcao que pede os dois locks em ordem numerica e solta na ordem inversa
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
                gravar_recurso(pedido, primeiro, senha_primeiro);
                // fecha a conexao uma vez para testar o reenvio apos a primeira escrita
                if (INTERROMPER_PAR && !par_interrompido && pedido.equals("1-5")) {
                    par_interrompido = true;
                    System.out.println("PAR_INTERROMPIDO " + pedido + " apos=" + primeiro);
                    throw new IOException("Interrupcao controlada entre escritas");
                }
                gravar_recurso(pedido, segundo, senha_segundo);
            } finally {
                lock_segundo.unlock();
            }
        } finally {
            lock_primeiro.unlock();
        }
    }

    // Funcao que atende um pedido do cliente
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
        String recurso = buscar_recurso(pedido);
        if (partes.length >= 3) {
            recurso = partes[2];
        }
        if (partes.length == 4) {
            int numero_a = Integer.parseInt(recurso.substring(1));
            int numero_b = Integer.parseInt(partes[3].substring(1));
            if (numero_a == numero_b) {
                saida.println("ERROR par_invalido");
                return;
            }
            escrever_par(pedido, numero_a, numero_b);
        } else {
            escrever_pedido(pedido, recurso);
        }
        saida.println("COMMITTED " + pedido);
    }

    // Funcao que inicia o membro do Sync e conecta no Store
    static void iniciar_sync(int id) throws IOException {
        var config = ClusterStore.criar_configuracao("tp3-sync", 5700 + id, ENDERECOS);
        config.getCPSubsystemConfig().setCPMemberCount(5);
        sync = Hazelcast.newHazelcastInstance(config);
        ClientConfig cliente = new ClientConfig();
        cliente.setClusterName("tp3-store");
        cliente.getNetworkConfig().addAddress(ClusterStore.ENDERECOS.split(","));
        cliente.setProperty("hazelcast.client.operation.fail.on.indeterminate.state", "true");
        store = HazelcastClient.newHazelcastClient(cliente);

        try (ServerSocket servidor = new ServerSocket(6000 + id, 10, InetAddress.getByName("127.0.0.1"))) {
            System.out.println("SERVIDOR_PRONTO id=" + id);
            while (true) {
                try (Socket socket = servidor.accept()) {
                    atender_cliente(socket, id);
                } catch (IOException | RuntimeException erro) {
                    System.err.println("ERRO " + erro);
                }
            }
        }
    }
}
