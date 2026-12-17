import com.hazelcast.config.Config;
import com.hazelcast.config.MapConfig;
import com.hazelcast.core.Hazelcast;
import com.hazelcast.core.HazelcastInstance;
import com.hazelcast.map.IMap;
import java.io.BufferedReader;
import java.io.InputStreamReader;

// Cluster Store: tres processos que guardam os Rs e suas copias no IMap "recursos"
// No IMap, a chave e o nome do R e o valor e a lista de pedidos gravados
//   "R1" -> "1-1,5-2,4-3,"
public class ClusterStore {
    static final String ENDERECOS = "127.0.0.1:5801,127.0.0.1:5802,127.0.0.1:5803";
    static final int TOTAL_R = 5;

    // Funcao que inicia um Store e recebe comandos do experimento
    static void iniciar_store(int id) throws Exception {
        Config config = criar_configuracao("tp3-store", 5800 + id, ENDERECOS);
        config.addMapConfig(configurar_backups());

        // a partir daqui este processo e membro do cluster e guarda dados
        HazelcastInstance membro = Hazelcast.newHazelcastInstance(config);
        System.out.println("PRONTO");
        atender_comandos(membro);
    }

    // Funcao que define quantas copias cada R tem alem do dono
    static MapConfig configurar_backups() {
        // 2 e o padrao, 0 serve para o teste sem backup
        int sincronos = Integer.parseInt(System.getenv().getOrDefault("SINCRONOS", "2"));
        if (sincronos != 0 && sincronos != 2) {
            throw new IllegalArgumentException("Use 0 ou 2 backups sincronos.");
        }
        System.out.println("BACKUPS " + sincronos + " 0");

        MapConfig mapa = new MapConfig("recursos");
        mapa.setBackupCount(sincronos);    // a escrita espera estas copias
        mapa.setAsyncBackupCount(0);       // nenhuma copia feita depois da confirmacao
        mapa.setReadBackupData(true);      // cada Store pode ler a propria copia
        return mapa;
    }

    // Funcao que configura nome, porta e membros de um cluster (o Sync tambem usa)
    static Config criar_configuracao(String nome, int porta, String enderecos) {
        Config config = new Config();
        config.setClusterName(nome);

        // porta fixa e so nesta maquina
        var rede = config.getNetworkConfig();
        rede.setPort(porta).setPortAutoIncrement(false);
        rede.getInterfaces().setEnabled(true).addInterface("127.0.0.1");

        // os membros se encontram pela lista de enderecos, sem busca automatica
        var entrada = rede.getJoin();
        entrada.getAutoDetectionConfig().setEnabled(false);
        entrada.getMulticastConfig().setEnabled(false);
        entrada.getTcpIpConfig().setEnabled(true);
        for (String endereco : enderecos.split(",")) {
            entrada.getTcpIpConfig().addMember(endereco);
        }
        return config;
    }

    // Funcao que le os comandos que o script Python envia pela entrada padrao
    static void atender_comandos(HazelcastInstance membro) throws Exception {
        var teclado = new BufferedReader(new InputStreamReader(System.in));
        while (true) {
            String comando = teclado.readLine();
            if (comando == null) {
                return;
            }
            switch (comando) {
                case "estado" -> mostrar_estado(membro);
                case "ping" -> mostrar_saude(membro);
                default -> {
                    // "recebido" ou "propagacao": arma a queda neste processo
                    Atualizacao.falha = comando;
                    System.out.println("ARMADO");
                }
            }
        }
    }

    // Funcao que mostra a particao, o dono e o historico de cada R visto por este Store
    static void mostrar_estado(HazelcastInstance membro) {
        IMap<String, String> mapa = membro.getMap("recursos");
        for (int numero = 1; numero <= TOTAL_R; numero++) {
            String recurso = "R" + numero;
            var particao = membro.getPartitionService().getPartition(recurso);
            int dono = particao.getOwner().getAddress().getPort();
            System.out.println("ESTADO " + recurso + " " + particao.getPartitionId()
                + " " + dono + " " + mapa.get(recurso));
        }
        System.out.println("FIM_ESTADO");
    }

    // Funcao que mostra quantos Stores estao ativos e se as copias estao em dia
    static void mostrar_saude(HazelcastInstance membro) {
        int total = membro.getCluster().getMembers().size();
        boolean seguro = membro.getPartitionService().isClusterSafe();
        System.out.println("PING " + total + " " + seguro);
    }
}
