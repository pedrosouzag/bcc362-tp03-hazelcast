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
def verificar_pedidos(pasta, recursos, confirmados):
    efeitos = contar_efeitos(recursos)
    repeticoes = 0
    perdas = 0
    pendentes = 0
    with open(pasta / "pedidos.csv", "w", encoding="utf-8") as arquivo:
        arquivo.write("pedido,confirmado,efeitos,situacao\n")
        for cliente in range(1, TOTAL_CLIENTES + 1):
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


"""Funcao que calcula os resultados de uma rodada"""
def verificar_rodada(pasta):
    total_r = int(pasta.name.split("-")[0][1:])
    recursos = ler_historico(pasta, total_r)
    confirmados, latencias, instantes, reenvios, queda = ler_eventos(pasta)
    repeticoes, perdas, pendentes = verificar_pedidos(pasta, recursos, confirmados)
    intervalo, recuperacao = calcular_tempos(instantes, queda)
    mediana = "?"
    p95 = "?"
    if latencias:
        latencias.sort()
        mediana = statistics.median(latencias)
        posicao = math.ceil(len(latencias) * 0.95) - 1
        p95 = latencias[posicao]
    total = len(set(confirmados))
    print(f"{pasta.name},{total},{reenvios},{repeticoes},{perdas},{pendentes},"
          f"{mediana},{p95},{intervalo},{recuperacao}")


if __name__ == "__main__":
    print("rodada,confirmados,reenvios,extras,perdas,pendentes,mediana_ms,p95_ms,intervalo_ms,recuperacao_ms")
    for pasta in sorted(Path(sys.argv[1]).iterdir()):
        if pasta.is_dir():
            verificar_rodada(pasta)
