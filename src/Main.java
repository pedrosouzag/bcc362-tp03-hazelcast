// Ponto de entrada. O mesmo programa vira Store, Sync ou cliente conforme o argumento
//   Main store 1     inicia o Store 1
//   Main sync 1      inicia o Sync 1
//   Main cliente 1   inicia o cliente 1
public class Main {
    // Funcao que inicia o processo escolhido
    public static void main(String[] args) throws Exception {
        switch (args[0]) {
            case "store" -> ClusterStore.iniciar_store(Integer.parseInt(args[1]));
            case "sync" -> ClusterSync.iniciar_sync(Integer.parseInt(args[1]));
            case "cliente" -> Cliente.executar(args);
            default -> throw new IllegalArgumentException("Use store, sync ou cliente");
        }
    }
}
