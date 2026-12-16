import com.hazelcast.config.Config;
import com.hazelcast.config.MapConfig;
import com.hazelcast.core.Hazelcast;
import com.hazelcast.core.HazelcastInstance;
import com.hazelcast.map.IMap;
import java.io.BufferedReader;
import java.io.InputStreamReader;

public class ClusterStore {
    static final String ENDERECOS = "127.0.0.1:5801,127.0.0.1:5802,127.0.0.1:5803";
    static final int TOTAL_R = Integer.parseInt(System.getenv().getOrDefault("TOTAL_R", "1"));

    // Funcao que configura a comunicacao entre os membros
    static Config criar_configuracao(String nome, int porta, String enderecos) {
        Config config = new Config();
        config.setClusterName(nome);
        var rede = config.getNetworkConfig();
        rede.setPort(porta).setPortAutoIncrement(false);
        rede.getInterfaces().setEnabled(true).addInterface("127.0.0.1");
        var entrada = rede.getJoin();
        entrada.getAutoDetectionConfig().setEnabled(false);
        entrada.getMulticastConfig().setEnabled(false);
        entrada.getTcpIpConfig().setEnabled(true);
        for (String endereco : enderecos.split(",")) {
            entrada.getTcpIpConfig().addMember(endereco);
        }
        return config;
    }

    // Funcao que mostra a particao e o historico visto por este membro
    static void mostrar_estado(HazelcastInstance membro) {
        IMap<String, String> mapa = membro.getMap("recursos");
        var particoes = membro.getPartitionService();
        for (int numero = 1; numero <= TOTAL_R; numero++) {
            String recurso = "R" + numero;
            var particao = particoes.getPartition(recurso);
            int dono = particao.getOwner().getAddress().getPort();
            String historico = mapa.get(recurso);
            System.out.println("ESTADO " + recurso + " " + particao.getPartitionId()
                + " " + dono + " " + historico);
        }
        System.out.println("FIM_ESTADO");
    }

    // Funcao que inicia uma replica e recebe comandos do experimento
    static void iniciar_store(int id) throws Exception {
        Config config = criar_configuracao("tp3-store", 5800 + id, ENDERECOS);
        MapConfig mapa = new MapConfig("recursos");
        int sincronos = Integer.parseInt(System.getenv().getOrDefault("SINCRONOS", "2"));
        int assincronos = Integer.parseInt(System.getenv().getOrDefault("ASSINCRONOS", "0"));
        mapa.setBackupCount(sincronos);
        mapa.setAsyncBackupCount(assincronos);
        System.out.println("BACKUPS " + sincronos + " " + assincronos);
        mapa.setReadBackupData(true);
        config.addMapConfig(mapa);

        var membro = Hazelcast.newHazelcastInstance(config);
        var teclado = new BufferedReader(new InputStreamReader(System.in));
        System.out.println("PRONTO");
        while (true) {
            String comando = teclado.readLine();
            if (comando == null) return;
            if (comando.equals("estado")) {
                mostrar_estado(membro);
            } else if (comando.equals("ping")) {
                int total = membro.getCluster().getMembers().size();
                boolean seguro = membro.getPartitionService().isClusterSafe();
                System.out.println("PING " + total + " " + seguro);
            } else {
                Atualizacao.falha = comando;
                System.out.println("ARMADO");
            }
        }
    }
}
