import math
import statistics
import sys
from pathlib import Path

TOTAL_CLIENTES = 5
TOTAL_PEDIDOS = 10


"""Funcao que le as linhas de um arquivo"""
def ler_linhas(caminho):
    with open(caminho, encoding="utf-8", errors="replace") as arquivo:
        return arquivo.readlines()


"""Funcao que compara as tres leituras depois da reintegracao"""
def ler_historico(pasta, total_r):
    estados = []
    for caminho in pasta.glob("*.final"):
        recursos = {}
        for linha in ler_linhas(caminho):
            if not linha.startswith("ESTADO "):
                continue
            partes = linha.split()
            historico = partes[4].strip(",")
            if historico == "null":
                historico = ""
            recursos[partes[1]] = historico
        if len(recursos) != total_r:
            return None
        estados.append(recursos)

    if len(estados) != 3:
        return None
    if estados[0] != estados[1] or estados[0] != estados[2]:
        return None
    return estados[0]


"""Funcao que conta as ocorrencias de cada pedido"""
def contar_efeitos(recursos):
    efeitos = {}
    if recursos == None:
        return efeitos
    for recurso in recursos:
        for pedido in recursos[recurso].split(","):
            if not pedido:
                continue
            efeitos[pedido] = efeitos.get(pedido, 0) + 1
    return efeitos


"""Funcao que separa os eventos registrados pelos processos"""
def ler_eventos(pasta):
    confirmados = []
    latencias = []
    instantes = []
    reenvios = 0
    queda = 0
    for caminho in pasta.glob("*.log"):
        for linha in ler_linhas(caminho):
            partes = linha.split()
            if linha.startswith("QUEDA "):
                queda = int(partes[3])
            if linha.startswith("ENVIO ") and int(partes[2]) > 1:
                reenvios += 1
            if linha.startswith("FIM "):
                instantes.append(int(partes[2]))
            if linha.startswith("COMMITTED "):
                pedido = partes[2].split("=")[1]
                latencia = int(partes[3].split("=")[1])
                confirmados.append(pedido)
                latencias.append(latencia)
    return confirmados, latencias, instantes, reenvios, queda


"""Funcao que mede o intervalo de confirmacoes ao redor da queda"""
def calcular_tempos(instantes, queda):
    if not queda:
        return "-", "-"
    anterior = queda
    instantes.sort()
    for instante in instantes:
        if instante < queda:
            anterior = instante
            continue
        return instante - anterior, instante - queda
    return "?", "?"


"""Funcao que confere cada pedido previsto na carga"""
def verificar_pedidos(pasta, recursos, confirmados, clientes=TOTAL_CLIENTES):
    efeitos = contar_efeitos(recursos)
    repeticoes = 0
    perdas = 0
    pendentes = 0
    with open(pasta / "pedidos.csv", "w", encoding="utf-8") as arquivo:
        arquivo.write("pedido,confirmado,efeitos,situacao\n")
        for cliente in range(1, clientes + 1):
            for sequencia in range(1, TOTAL_PEDIDOS + 1):
                pedido = f"{cliente}-{sequencia}"
                quantidade = efeitos.get(pedido, 0)
                confirmado = pedido in confirmados
                if recursos == None:
                    situacao = "desconhecida"
                    quantidade = "?"
                    pendentes += 1
                elif quantidade == 0:
                    situacao = "nao aplicado"
                    pendentes += 1
                    if confirmado:
                        perdas += 1
                elif quantidade == 1:
                    situacao = "aplicado uma vez"
                else:
                    situacao = "aplicado mais de uma vez"
                    repeticoes += quantidade - 1
                arquivo.write(f"{pedido},{confirmado},{quantidade},{situacao}\n")
    if recursos == None:
        return "?", "?", pendentes
    return repeticoes, perdas, pendentes


"""Funcao que le o dono e os pedidos em cada etapa da falha"""
def ler_etapa(pasta, etapa):
    caminho = next(pasta.glob(f"*.{etapa}"))
    pedidos = {}
    donos = {}
    for linha in ler_linhas(caminho):
        if not linha.startswith("ESTADO "):
            continue
        _, recurso, particao, porta, historico = linha.split()
        donos[recurso] = int(porta) - 5800
        pedidos[recurso] = []
        if historico != "null":
            pedidos[recurso] = historico.strip(",").split(",")
    return pedidos, donos


"""Funcao que confere os sorteios e os ids antes e depois da queda"""
def comparar_historicos(pasta, recursos):
    sorteios = {}
    for caminho in pasta.glob("cliente*.log"):
        for linha in ler_linhas(caminho):
            if linha.startswith("SORTEIO "):
                _, pedido, recurso = linha.split()
                sorteios[pedido] = recurso

    antes, donos_antes = ler_etapa(pasta, "antes")
    depois, donos_depois = ler_etapa(pasta, "depois")
    final, donos_finais = ler_etapa(pasta, "final")
    with open(pasta / "recursos.csv", "w", encoding="utf-8") as arquivo:
        arquivo.write("recurso,dono_antes,dono_depois,dono_final,antes,depois,final,perdidos,fora_do_recurso\n")
        for recurso in recursos:
            perdidos = []
            errados = []
            for pedido in antes[recurso]:
                if pedido not in final[recurso]:
                    perdidos.append(pedido)
            for pedido in final[recurso]:
                if sorteios.get(pedido) != recurso:
                    errados.append(pedido)
            lista_perdidos = " ".join(perdidos)
            lista_errados = " ".join(errados)
            arquivo.write(f"{recurso},{donos_antes[recurso]},{donos_depois[recurso]},"
                          f"{donos_finais[recurso]},{len(antes[recurso])},{len(depois[recurso])},"
                          f"{len(final[recurso])},{lista_perdidos},{lista_errados}\n")


"""Funcao que le o resumo do observador, se a rodada teve observador"""
def ler_observador(pasta):
    caminho = pasta / "observador.log"
    if not caminho.exists():
        return "-", "-"
    resumo = [linha for linha in ler_linhas(caminho) if linha.startswith("RESUMO ")]
    if not resumo:
        return "?", "?"
    campos = dict(parte.split("=") for parte in resumo[-1].split()[1:])
    return campos["maximo_por_r"], campos["sobreposicoes"]


"""Funcao que calcula os resultados de uma rodada"""
def verificar_rodada(pasta, terminal=0):
    total_r = int(pasta.name.split("-")[0][1:])
    recursos = ler_historico(pasta, total_r)
    confirmados, latencias, instantes, reenvios, queda = ler_eventos(pasta)
    clientes = TOTAL_CLIENTES
    partes = pasta.name.split("-")
    if partes[1].startswith("c") and partes[1][1:].isdigit():
        clientes = int(partes[1][1:])
    repeticoes, perdas, pendentes = verificar_pedidos(pasta, recursos, confirmados, clientes)
    if (pasta / "repeticao.log").exists() and recursos != None:
        comparar_historicos(pasta, recursos)
    intervalo, recuperacao = calcular_tempos(instantes, queda)
    mediana = "?"
    p95 = "?"
    if latencias:
        latencias.sort()
        mediana = statistics.median(latencias)
        posicao = math.ceil(len(latencias) * 0.95) - 1
        p95 = latencias[posicao]
    total = len(set(confirmados))
    maximo_r, sobreposicoes = ler_observador(pasta)
    # 1 mostra o resumo na tela, 0 gera uma linha do csv
    if terminal == 1:
        print(f"Pedidos previstos  {clientes * TOTAL_PEDIDOS}")
        print(f"Confirmados        {total}")
        print(f"Reenvios           {reenvios}")
        print(f"Efeitos extras     {repeticoes}")
        print(f"Perdas             {perdas}")
        print(f"Mediana em ms      {mediana}")
        print(f"Maximo em um R     {maximo_r}")
        print(f"Sobreposicoes      {sobreposicoes}")
        return
    print(f"{pasta.name},{total},{reenvios},{repeticoes},{perdas},{pendentes},"
          f"{mediana},{p95},{intervalo},{recuperacao},{maximo_r},{sobreposicoes}")


if __name__ == "__main__":
    print("rodada,confirmados,reenvios,extras,perdas,pendentes,mediana_ms,p95_ms,intervalo_ms,recuperacao_ms,maximo_por_r,sobreposicoes")
    for pasta in sorted(Path(sys.argv[1]).iterdir()):
        if pasta.is_dir() and pasta.name.startswith("r") and "-" in pasta.name and "-pares-" not in pasta.name:
            verificar_rodada(pasta)
