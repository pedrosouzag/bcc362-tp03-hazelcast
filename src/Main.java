// o mesmo programa vira store, sync, cliente ou observador, depende do argumento
public class Main {
    // funcao que inicia o processo escolhido
    public static void main(String[] args) throws Exception {
        switch (args[0]) {
            case "store" -> ClusterStore.iniciar_store(Integer.parseInt(args[1]));
            case "sync" -> ClusterSync.iniciar_sync(Integer.parseInt(args[1]));
            case "cliente" -> Cliente.executar(args);
            case "observador" -> Observador.iniciar_observador();
            default -> throw new IllegalArgumentException("Use store, sync, cliente ou observador");
        }
    }
}
