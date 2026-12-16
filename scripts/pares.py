import os
from pathlib import Path

import executar as teste
from verificar import ler_eventos, ler_historico, ler_linhas

TOTAL_R = 5


# Funcao que confere o destino de cada pedido e os dois locks obtidos
def conferir_pedidos(pasta):
    esperados = {f"R{numero}": set() for numero in range(1, TOTAL_R + 1)}
    pedidos = set()
    for cliente in teste.CLIENTES:
        pares = {}
        for linha in ler_linhas(pasta / f"cliente{cliente}.log"):
            if linha.startswith("PEDIDO_PAR "):
                _, pedido, primeiro, segundo = linha.split()
                pares[pedido] = (primeiro, segundo)
        ordem = {}
        solicitacoes = {}
        for linha in ler_linhas(pasta / f"sync{cliente}.log"):
            if linha.startswith("PAR "):
                _, pedido, primeiro, segundo, _ = linha.split()
                solicitacoes[pedido] = (primeiro, segundo)
            if linha.startswith("LOCK_PAR "):
                _, pedido, recurso = linha.split()
                ordem.setdefault(pedido, []).append(recurso)
        if len(pares) != 10 or pares != solicitacoes:
            raise RuntimeError(f"Pedidos incompletos no cliente {cliente}")
        for pedido, par in pares.items():
            pedidos.add(pedido)
            for recurso in par:
                esperados[recurso].add(pedido)
            crescente = sorted(par)  # o experimento usa apenas R1 ate R5
            obtidos = ordem.get(pedido, [])
            if not obtidos or len(obtidos) % 2 or obtidos != crescente * (len(obtidos) // 2):
                raise RuntimeError(f"Ordem incorreta no pedido {pedido}")
    confirmados, _, _, reenvios, _ = ler_eventos(pasta)
    if len(confirmados) != len(pedidos) or set(confirmados) != pedidos:
        raise RuntimeError("A carga terminou com pedidos sem confirmação")
    recursos = ler_historico(pasta, TOTAL_R)
    if recursos is None:
        raise RuntimeError("Os três membros devolveram histórias diferentes")
    efeitos = 0
    for recurso, historico in recursos.items():
        ids = historico.split(",") if historico else []
        if len(ids) != len(set(ids)) or set(ids) != esperados[recurso]:
            raise RuntimeError(f"Histórico incorreto de {recurso}")
        efeitos += len(ids)
    return len(confirmados), efeitos, reenvios


# Funcao que verifica o ponto de interrupcao e a deduplicacao no primeiro R
def conferir_interrupcao(pasta):
    sync = ler_linhas(pasta / "sync1.log")
    corte = sync.index("PAR_INTERROMPIDO 1-5 apos=R1\n")
    antes = sync[:corte]
    depois = sync[corte + 1:]
    if not any(linha.startswith("GRAVADO 1-5 ") for linha in antes):
        raise RuntimeError("A primeira escrita não chegou ao Store")
    if any(linha.startswith("ACQUIRE R2 1-5 ") for linha in antes):
        raise RuntimeError("O corte ocorreu depois da segunda escrita")
    if not any(linha.startswith("ACQUIRE R2 1-5 ") for linha in depois):
        raise RuntimeError("O reenvio não alcançou R2")
    for arquivo in pasta.glob("store*.log"):
        if any(linha.startswith("REPETIDO 1-5 ") for linha in ler_linhas(arquivo)):
            return
    raise RuntimeError("O Store não registrou a deduplicação do pedido interrompido")


# Funcao que inicia uma carga e so aceita resultado completo
def rodar(cenario, numero):
    pasta = Path("rodadas") / f"r5-pares-{cenario}-{numero}"
    pasta.mkdir(parents=True)
    teste.pasta = pasta
    os.environ["INTERROMPER_PAR"] = "1" if cenario == "interrupcao" else "0"
    print(f"Iniciando {pasta}", flush=True)
    try:
        teste.executar_rodada("normal")
        confirmados, efeitos, reenvios = conferir_pedidos(pasta)
        if cenario == "interrupcao":
            conferir_interrupcao(pasta)
        with open(pasta / "resumo.csv", "w", encoding="utf-8") as arquivo:
            arquivo.write("cenario,rodada,confirmados,incrementos,reenvios\n")
            arquivo.write(f"{cenario},{numero},{confirmados},{efeitos},{reenvios}\n")
        print(f"{cenario} {numero} | {confirmados} pedidos, {efeitos} incrementos e {reenvios} reenvios", flush=True)
    finally:
        teste.encerrar_processos()


if __name__ == "__main__":
    os.environ.update(PEDIDOS_EM_PAR="1", SINCRONOS="2", CLIENTE_SEMENTE="362")
    rodar("normal", 1)
    rodar("interrupcao", 1)

