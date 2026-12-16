import com.hazelcast.map.EntryProcessor;
import java.util.Map;

public class Atualizacao implements EntryProcessor<String, String, Integer> {
    static volatile String falha = "";
    String pedido;
    boolean copia;

    // Funcao que guarda o pedido que vai rodar no Store
    Atualizacao(String pedido, boolean copia) {
        this.pedido = pedido;
        this.copia = copia;
    }

    // Funcao que interrompe apenas o processo escolhido pelo teste
    void verificar_falha(String momento) {
        if (falha.equals(momento) && pedido.equals("1-5")) {
            System.out.println("QUEDA " + momento + " " + pedido + " " + System.currentTimeMillis());
            Runtime.getRuntime().halt(33);
        }
    }

    // Funcao que atualiza uma entrada por vez na thread da particao
    public Integer process(Map.Entry<String, String> entrada) {
        if (copia) {
            verificar_falha("propagacao");
        } else {
            verificar_falha("recebido");
        }

        // a posicao no historico e a versao do pedido
        String historico = entrada.getValue();
        if (historico == null) historico = "";
        int contador = 0;
        for (String anterior : historico.split(",")) {
            if (anterior.isEmpty()) continue;
            contador++;
            if (anterior.equals(pedido)) {
                System.out.println("REPETIDO " + pedido + " " + contador);
                return contador;
            }
        }
        historico = historico + pedido + ",";
        entrada.setValue(historico);
        contador++;
        System.out.println("APLICADO " + entrada.getKey() + " " + pedido
            + " versao=" + contador + " copia=" + copia);
        return contador;
    }

    // Funcao que identifica a execucao feita no backup
    public Atualizacao getBackupProcessor() {
        return new Atualizacao(pedido, true);
    }
}
