import com.hazelcast.map.EntryProcessor;
import java.util.Map;

// Operacao que grava um pedido em um R
// O Sync envia este objeto e ele roda dentro do Store, no dono do R e depois nos backups
public class Atualizacao implements EntryProcessor<String, String, Integer> {
    static final String PEDIDO_DO_TESTE = "1-5";   // pedido usado para provocar as quedas
    static volatile String falha = "";             // queda armada pelo script (vazio = nenhuma)

    String pedido;    // numero do pedido, ex.: "1-5" = cliente 1, pedido 5
    boolean copia;    // false = rodando no dono, true = rodando em um backup

    // Funcao que guarda o pedido que vai rodar no Store
    Atualizacao(String pedido, boolean copia) {
        this.pedido = pedido;
        this.copia = copia;
    }

    // Funcao que confere se o pedido ja existe e so grava se for novo
    // Conferir e gravar sao uma operacao so, ninguem mexe neste R no meio
    public Integer process(Map.Entry<String, String> entrada) {
        // queda provocada no teste, antes de ler ou gravar
        verificar_falha(copia ? "propagacao" : "recebido");

        // historico do R, ex.: "5-1,4-2,3-3," (null = nenhum pedido ainda)
        String historico = entrada.getValue();
        if (historico == null) {
            historico = "";
        }

        // procura o pedido e conta quantos ja existem
        int contador = 0;
        for (String anterior : historico.split(",")) {
            if (anterior.isEmpty()) {
                continue;
            }
            contador++;
            if (anterior.equals(pedido)) {
                // reenvio: devolve a posicao antiga e nao grava de novo
                System.out.println("REPETIDO " + pedido + " " + contador);
                return contador;
            }
        }

        // pedido novo: grava no fim e devolve a posicao dele, que chamamos de versao
        contador++;
        entrada.setValue(historico + pedido + ",");
        System.out.println("APLICADO " + entrada.getKey() + " " + pedido
            + " versao=" + contador + " copia=" + copia);
        return contador;
    }

    // Funcao que entrega ao Hazelcast a operacao que os backups vao repetir
    public Atualizacao getBackupProcessor() {
        return new Atualizacao(pedido, true);
    }

    // Funcao que derruba este processo na hora, se a queda deste momento foi armada
    void verificar_falha(String momento) {
        if (falha.equals(momento) && pedido.equals(PEDIDO_DO_TESTE)) {
            System.out.println("QUEDA " + momento + " " + pedido + " " + System.currentTimeMillis());
            Runtime.getRuntime().halt(33);
        }
    }
}
