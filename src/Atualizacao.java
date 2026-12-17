import com.hazelcast.map.EntryProcessor;
import java.util.Map;

// operacao que grava um pedido em um r, o sync manda e ela roda dentro do store
public class Atualizacao implements EntryProcessor<String, String, Integer> {
    static final String PEDIDO_DO_TESTE = "1-5";   // pedido usado pra provocar as quedas
    static volatile String falha = "";             // queda que o script armou, vazio = nenhuma

    String pedido;    // cliente e sequencia, 1-5 e o pedido 5 do cliente 1
    boolean copia;    // false = dono, true = backup

    // funcao que guarda o pedido que vai rodar no store
    Atualizacao(String pedido, boolean copia) {
        this.pedido = pedido;
        this.copia = copia;
    }

    // funcao que confere se o pedido ja existe e so grava se for novo, tudo numa operacao so
    public Integer process(Map.Entry<String, String> entrada) {
        // queda do teste, antes de ler ou gravar
        verificar_falha(copia ? "propagacao" : "recebido");

        // pega a lista de pedidos do r, null quer dizer que ainda nao tem nenhum
        String historico = entrada.getValue();
        if (historico == null) {
            historico = "";
        }

        // procura o pedido na lista e vai contando
        int contador = 0;
        for (String anterior : historico.split(",")) {
            if (anterior.isEmpty()) {
                continue;
            }
            contador++;
            if (anterior.equals(pedido)) {
                // ja existe, devolve a posicao e nao grava de novo
                System.out.println("REPETIDO " + pedido + " " + contador);
                return contador;
            }
        }

        // pedido novo, grava no final e devolve a posicao, que e a versao
        contador++;
        entrada.setValue(historico + pedido + ",");
        System.out.println("APLICADO " + entrada.getKey() + " " + pedido
            + " versao=" + contador + " copia=" + copia);
        return contador;
    }

    // funcao que devolve a mesma operacao pros backups, com copia = true
    public Atualizacao getBackupProcessor() {
        return new Atualizacao(pedido, true);
    }

    // funcao que derruba o processo no momento escolhido pelo teste
    void verificar_falha(String momento) {
        if (falha.equals(momento) && pedido.equals(PEDIDO_DO_TESTE)) {
            System.out.println("QUEDA " + momento + " " + pedido + " " + System.currentTimeMillis());
            Runtime.getRuntime().halt(33);
        }
    }
}
