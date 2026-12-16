import com.hazelcast.client.HazelcastClient;
import com.hazelcast.client.config.ClientConfig;
import com.hazelcast.core.Hazelcast;
import com.hazelcast.core.HazelcastInstance;
import com.hazelcast.map.IMap;
import java.io.*;
import java.net.*;

public class ClusterSync {
    static final String ENDERECOS = "127.0.0.1:5701,127.0.0.1:5702,127.0.0.1:5703,127.0.0.1:5704,127.0.0.1:5705";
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
            IMap<String, String> mapa = store.getMap("recursos");
            var particao = store.getPartitionService().getPartition(recurso);
            System.out.println("ACQUIRE " + recurso + " " + pedido + " fence=" + senha
                + " dono=" + particao.getOwner());
            Atualizacao escrita = new Atualizacao(pedido, false);
            int versao = mapa.executeOnKey(recurso, escrita);
            System.out.println("GRAVADO " + pedido + " versao=" + versao);
        } finally {
            lock.unlock();
        }
    }

    // Funcao que atende um pedido do cliente
    static void atender_cliente(Socket socket, int id) throws IOException {
        var entrada = new BufferedReader(new InputStreamReader(socket.getInputStream()));
        var saida = new PrintWriter(socket.getOutputStream(), true);
        String mensagem = entrada.readLine();
        if (mensagem == null || !mensagem.matches("WRITE (" + id + "|" + (id + 5) + ")-[1-9][0-9]?( R[1-9][0-9]?)?")) {
            saida.println("ERROR pedido_invalido");
            return;
        }
        String[] partes = mensagem.split(" ");
        String pedido = partes[1];
        String recurso = buscar_recurso(pedido);
        if (partes.length == 3) {
            recurso = partes[2];
            int numero = Integer.parseInt(recurso.substring(1));
            if (numero > ClusterStore.TOTAL_R) {
                saida.println("ERROR recurso_invalido");
                return;
            }
        }
        escrever_pedido(pedido, recurso);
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
