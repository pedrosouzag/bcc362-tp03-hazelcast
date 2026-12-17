import com.hazelcast.config.Config;
import com.hazelcast.config.MapConfig;
import com.hazelcast.core.Hazelcast;
import com.hazelcast.core.HazelcastInstance;
import com.hazelcast.map.IMap;
import java.io.BufferedReader;
import java.io.InputStreamReader;

// cluster store, tres processos que guardam os rs e as copias no imap recursos
// cada linha do imap e um r com a lista de pedidos dele, ex: r1 = 1-1,5-2,4-3,
public class ClusterStore {
    static final String ENDERECOS = "127.0.0.1:5801,127.0.0.1:5802,127.0.0.1:5803";
    static final int TOTAL_R = 5;

    // funcao que inicia um store
    static void iniciar_store(int id) throws Exception {
        Config config = criar_configuracao("tp3-store", 5800 + id, ENDERECOS);
        config.addMapConfig(configurar_backups());

        // entra no cluster como membro, guarda dados
        HazelcastInstance membro = Hazelcast.newHazelcastInstance(config);
        System.out.println("PRONTO");
        atender_comandos(membro);
    }

    // funcao que define quantos backups cada r tem
    static MapConfig configurar_backups() {
        // 2 e o padrao, 0 e o teste sem backup
        int sincronos = Integer.parseInt(System.getenv().getOrDefault("SINCRONOS", "2"));
        if (sincronos != 0 && sincronos != 2) {
            throw new IllegalArgumentException("Use 0 ou 2 backups sincronos.");
        }
        System.out.println("BACKUPS " + sincronos + " 0");

        MapConfig mapa = new MapConfig("recursos");
        mapa.setBackupCount(sincronos);    // sincrono, a escrita espera essas copias
        mapa.setAsyncBackupCount(0);       // assincrono, nao usamos
        mapa.setReadBackupData(true);      // deixa cada store ler a propria copia
        return mapa;
    }

    // funcao que configura nome, porta e membros do cluster, o sync tambem usa
    static Config criar_configuracao(String nome, int porta, String enderecos) {
        Config config = new Config();
        config.setClusterName(nome);

        // porta fixa, so nessa maquina
        var rede = config.getNetworkConfig();
        rede.setPort(porta).setPortAutoIncrement(false);
        rede.getInterfaces().setEnabled(true).addInterface("127.0.0.1");

        // os membros se acham pela lista de enderecos
        var entrada = rede.getJoin();
        entrada.getAutoDetectionConfig().setEnabled(false);
        entrada.getMulticastConfig().setEnabled(false);
        entrada.getTcpIpConfig().setEnabled(true);
        for (String endereco : enderecos.split(",")) {
            entrada.getTcpIpConfig().addMember(endereco);
        }
        return config;
    }

    // funcao que le os comandos que o script python manda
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
                    // recebido ou propagacao, arma a queda nesse processo
                    Atualizacao.falha = comando;
                    System.out.println("ARMADO");
                }
            }
        }
    }

    // funcao que mostra a particao, o dono e os pedidos de cada r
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

    // funcao que mostra quantos stores estao ativos e se as copias estao em dia
    static void mostrar_saude(HazelcastInstance membro) {
        int total = membro.getCluster().getMembers().size();
        boolean seguro = membro.getPartitionService().isClusterSafe();
        System.out.println("PING " + total + " " + seguro);
    }
}
