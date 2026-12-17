import java.io.*;
import java.net.*;
import java.util.HashMap;
import java.util.Map;


public class Observador {
    static final int PORTA = 7000;

    static final Map<String, Integer> ativos = new HashMap<>();   // quantos estao dentro de cada R agora
    static final Map<String, Integer> maximo = new HashMap<>();   // maior valor visto em cada R
    static int entradas, saidas, sobreposicoes, erros;
    static int dentro_total, paralelos;   // Rs diferentes ocupados ao mesmo tempo

    // Funcao que inicia o servidor e le comandos do experimento pela entrada padrao
    static void iniciar_observador() throws IOException {
        ServerSocket servidor = new ServerSocket(PORTA, 50, InetAddress.getByName("127.0.0.1"));
        Thread aceitar = new Thread(() -> aceitar_syncs(servidor));
        aceitar.setDaemon(true);
        aceitar.start();
        System.out.println("OBSERVADOR_PRONTO porta=" + PORTA);

        // o script pede o resumo no fim da rodada
        var teclado = new BufferedReader(new InputStreamReader(System.in));
        String comando;
        while ((comando = teclado.readLine()) != null) {
            if (comando.equals("resumo")) {
                System.out.println(resumo());
            }
        }
    }

    // Funcao que aceita a conexao de cada Sync, uma thread para cada
    static void aceitar_syncs(ServerSocket servidor) {
        while (true) {
            try {
                Socket socket = servidor.accept();
                Thread atender = new Thread(() -> atender_sync(socket));
                atender.setDaemon(true);
                atender.start();
            } catch (IOException erro) {
                System.out.println("OBS_ERRO " + erro);
            }
        }
    }

    // Funcao que le os avisos de um Sync ate ele desconectar
    static void atender_sync(Socket socket) {
        try (socket;
             var entrada = new BufferedReader(new InputStreamReader(socket.getInputStream()));
             var saida = new PrintWriter(socket.getOutputStream(), true)) {
            String linha;
            while ((linha = entrada.readLine()) != null) {
                registrar(linha);
                saida.println("OK");   // so responde depois de registrar
            }
        } catch (IOException erro) {
            // Sync encerrado, nada a fazer
        }
    }

    // Funcao que atualiza a contagem; synchronized para os avisos entrarem um de cada vez
    static synchronized void registrar(String linha) {
        String[] partes = linha.split(" ");
        if (partes.length != 3) {
            erros++;
            System.out.println("OBS_INVALIDO " + linha);
            return;
        }
        String evento = partes[0], recurso = partes[1], pedido = partes[2];
        int agora = ativos.getOrDefault(recurso, 0);

        if (evento.equals("BEGIN")) {
            agora++;
            entradas++;
            dentro_total++;
            paralelos = Math.max(paralelos, dentro_total);
            if (agora > 1) {
                sobreposicoes++;
                System.out.println("VIOLACAO " + recurso + " " + pedido + " ativos=" + agora);
            }
            maximo.put(recurso, Math.max(maximo.getOrDefault(recurso, 0), agora));
        } else if (evento.equals("END")) {
            if (agora == 0) {
                erros++;
                System.out.println("OBS_SAIDA_SEM_ENTRADA " + recurso + " " + pedido);
                return;
            }
            agora--;
            saidas++;
            dentro_total--;
        } else {
            erros++;
            System.out.println("OBS_INVALIDO " + linha);
            return;
        }
        ativos.put(recurso, agora);
        System.out.println("OBS " + evento + " " + recurso + " " + pedido + " ativos=" + agora
            + " rs_ocupados=" + dentro_total + " " + System.currentTimeMillis());
    }

    // Funcao que monta o resumo da rodada
    static synchronized String resumo() {
        int maior = 0;
        for (int valor : maximo.values()) maior = Math.max(maior, valor);
        return "RESUMO entradas=" + entradas + " saidas=" + saidas + " maximo_por_r=" + maior
            + " rs_ao_mesmo_tempo=" + paralelos + " sobreposicoes=" + sobreposicoes + " erros=" + erros;
    }
}
