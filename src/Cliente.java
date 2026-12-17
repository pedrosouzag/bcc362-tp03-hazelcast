import java.io.*;
import java.net.Socket;
import java.util.Map;
import java.util.Random;

// cliente, manda os pedidos pro sync dele e reenvia quando nao recebe committed
public class Cliente {
    static final int MAX_TENTATIVAS = 8;
    static final int TIMEOUT_MS = 4000;         // tempo maximo esperando a resposta
    static final int PAUSA_REENVIO_MS = 300;    // pausa antes de mandar de novo

    // guarda as opcoes do cliente
    static class Configuracao {
        int id;                    // numero do cliente, 1 a 5
        int total;                 // quantos pedidos vai fazer
        int esperaMin, esperaMax;  // pausa entre os pedidos, em ms
        int semente;               // semente do sorteio
        boolean sementeSorteada;   // true quando ninguem passou a semente
        long inicioMs;             // hora que todos comecam juntos, 0 = comeca na hora
        Random rnd;
    }

    // funcao que le um numero do ambiente, se nao existir usa o valor padrao
    static int ler_numero(Map<String, String> ambiente, String nome, int padrao) {
        String valor = ambiente.get(nome);
        if (valor == null) {
            return padrao;
        }
        return Integer.parseInt(valor);
    }

    // funcao que configura o cliente e a semente dos sorteios
    static Configuracao configurar(String[] args, Map<String, String> ambiente) {
        Configuracao c = new Configuracao();
        c.id = Integer.parseInt(args[1]);
        if (c.id < 1 || c.id > 5) {
            throw new IllegalArgumentException("Use um cliente de 1 a 5");
        }

        // -1 sorteia uma semente e imprime, pra dar pra repetir a rodada
        c.semente = ler_numero(ambiente, "CLIENTE_SEMENTE", -1);
        c.sementeSorteada = (c.semente == -1);
        if (c.sementeSorteada) {
            c.semente = new Random().nextInt(Integer.MAX_VALUE);
        }
        c.rnd = new Random((long) c.semente + c.id);   // soma o id pra cada cliente sortear diferente

        // hora combinada pra todos comecarem juntos
        String inicio = ambiente.get("CLIENTE_INICIO_MS");
        if (inicio != null) {
            c.inicioMs = Long.parseLong(inicio);
        }

        // numero de pedidos, o argumento vale mais que o ambiente
        int pedidos;
        if (args.length >= 3) {
            pedidos = Integer.parseInt(args[2]);
        } else {
            pedidos = ler_numero(ambiente, "CLIENTE_PEDIDOS", 0);
        }
        if (pedidos != 0 && (pedidos < 10 || pedidos > 50)) {
            throw new IllegalArgumentException("Pedidos: 0 para sorteio ou 10 a 50.");
        }
        c.total = pedidos;
        if (pedidos == 0) {
            c.total = 10 + c.rnd.nextInt(41);   // sorteia de 10 a 50
        }

        // pausa entre os pedidos, o argumento vale mais que o ambiente
        if (args.length >= 4) {
            c.esperaMin = Integer.parseInt(args[3]);
            c.esperaMax = c.esperaMin;
        } else {
            c.esperaMin = ler_numero(ambiente, "CLIENTE_ESPERA_MIN_MS", 1000);
            c.esperaMax = ler_numero(ambiente, "CLIENTE_ESPERA_MAX_MS", 5000);
        }
        // pausa 0 deixa todos disputando ao mesmo tempo
        if (c.esperaMin < 0 || c.esperaMax < c.esperaMin || c.esperaMax > 5000) {
            throw new IllegalArgumentException("Espera deve respeitar 0 <= minimo <= maximo <= 5000 ms.");
        }
        return c;
    }

    // funcao que manda todos os pedidos do cliente, um por vez
    static void executar(String[] args) throws Exception {
        Configuracao c = configurar(args, System.getenv());
        String aviso = c.sementeSorteada ? " (sorteada)" : "";
        System.out.println("CLIENTE id=" + c.id + " pedidos=" + c.total + " espera=" + c.esperaMin
            + ".." + c.esperaMax + "ms semente=" + c.semente + aviso);

        // espera ate a hora combinada
        long falta = c.inicioMs - System.currentTimeMillis();
        if (falta > 0) {
            Thread.sleep(falta);
        }

        boolean usar_pares = "1".equals(System.getenv("PEDIDOS_EM_PAR"));
        for (int seq = 1; seq <= c.total; seq++) {
            String pedido = c.id + "-" + seq;      // nome unico do pedido, ex: 3-7
            String mensagem = "WRITE " + pedido;   // nao fala o r, quem decide e o sync
            if (usar_pares) {
                mensagem += escolher_par(c.id, seq, pedido);
            }

            if (!enviar_pedido(c.id, pedido, mensagem)) {
                System.out.println("SEM_CONFIRMACAO " + pedido);
            }

            // pausa antes do proximo, menos no ultimo
            if (seq < c.total) {
                Thread.sleep(c.esperaMin + c.rnd.nextInt(c.esperaMax - c.esperaMin + 1));
            }
        }
        System.out.println("CLIENTE_CONCLUIDO id=" + c.id + " pedidos=" + c.total);
    }

    // funcao que manda um pedido e reenvia com o mesmo numero ate receber committed, false = acabaram as tentativas
    static boolean enviar_pedido(int id, String pedido, String mensagem) throws InterruptedException {
        long inicio = System.nanoTime();   // conta desde o primeiro envio
        for (int tentativa = 1; tentativa <= MAX_TENTATIVAS; tentativa++) {
            System.out.println("ENVIO " + pedido + " " + tentativa);
            // conecta no sync, saida manda e entrada recebe
            try (Socket socket = new Socket("127.0.0.1", 6000 + id);
                 PrintWriter saida = new PrintWriter(socket.getOutputStream(), true);
                 BufferedReader entrada = new BufferedReader(new InputStreamReader(socket.getInputStream()))) {

                socket.setSoTimeout(TIMEOUT_MS);
                saida.println(mensagem);

                // fica parado aqui ate o sync responder ou dar timeout
                String resposta = entrada.readLine();
                if (!("COMMITTED " + pedido).equals(resposta)) {
                    throw new IOException("Pedido " + pedido + " sem confirmacao valida: " + resposta);
                }

                System.out.println("COMMITTED cliente=" + id + " request_id=" + pedido
                    + " resposta_ms=" + (System.nanoTime() - inicio) / 1_000_000);
                System.out.println("FIM " + pedido + " " + System.currentTimeMillis());
                return true;
            } catch (IOException erro) {
                // sem resposta nao da pra saber se gravou, entao manda de novo
                System.out.println("DESCONHECIDO " + pedido + " " + erro);
                Thread.sleep(PAUSA_REENVIO_MS);
            }
        }
        return false;
    }

    // funcao que escolhe os dois rs do teste em par
    static String escolher_par(int id, int seq, String pedido) {
        int primeiro = (seq - 1) % ClusterStore.TOTAL_R + 1;
        int segundo = primeiro % ClusterStore.TOTAL_R + 1;
        // o pedido 5 usa r1 e r2, e nele que o teste para no meio
        if (seq == 5) {
            primeiro = 1;
            segundo = 2;
        }
        // cliente par pede ao contrario, pra ter risco de deadlock
        if (id % 2 == 0) {
            int troca = primeiro;
            primeiro = segundo;
            segundo = troca;
        }
        String par = " R" + primeiro + " R" + segundo;
        System.out.println("PEDIDO_PAR " + pedido + par);
        return par;
    }
}
