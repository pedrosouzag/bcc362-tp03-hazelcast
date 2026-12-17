import os
import subprocess
import sys
import time
from pathlib import Path

JAVA = ["java", "-Xmx160m", "-XX:ActiveProcessorCount=2", "-Dhazelcast.logging.type=none",
        "-Dhazelcast.partition.count=17", "-Dhazelcast.wait.seconds.before.join=1",
        "-Dhazelcast.shutdownhook.enabled=false", "-cp", "bin" + os.pathsep + "lib/*", "Main"]
PROCESSOS = {}
ARQUIVOS = {}
MEMBROS = [1, 2, 3]
CLIENTES = [1, 2, 3, 4, 5]


"""# Processos"""

"""Funcao que inicia um processo e separa a saida dele"""
def iniciar_processo(tipo, numero, nome):
    comando = JAVA + [tipo, str(numero)]
    if tipo == "cliente":
        comando.extend(["10", "150"])
    caminho = pasta / f"{nome}.log"
    with open(caminho, "w", encoding="utf-8") as arquivo:
        processo = subprocess.Popen(comando, stdin=subprocess.PIPE, stdout=arquivo,
                                    stderr=subprocess.STDOUT, text=True)
    PROCESSOS[nome] = processo
    ARQUIVOS[nome] = caminho


"""Funcao que le a saida de um processo"""
def ler_log(nome):
    with open(ARQUIVOS[nome], encoding="utf-8", errors="replace") as arquivo:
        return arquivo.read()


"""Funcao que aguarda uma resposta nova"""
def esperar_resposta(nome, resposta, inicio=0):
    limite = time.monotonic() + 90
    while time.monotonic() < limite:
        texto = ler_log(nome)[inicio:]
        if resposta in texto:
            return texto
        if PROCESSOS[nome].poll() != None:
            break
        time.sleep(0.05)
    raise RuntimeError(f"{nome} sem {resposta} {ler_log(nome)[-500:]}")


"""Funcao que envia um comando para o Store"""
def enviar_comando(nome, comando, resposta):
    inicio = len(ler_log(nome))
    entrada = PROCESSOS[nome].stdin
    entrada.write(f"{comando}\n")
    entrada.flush()
    return esperar_resposta(nome, resposta, inicio)


"""Funcao que espera a redistribuicao das particoes"""
def esperar_cluster(nomes):
    limite = time.monotonic() + 100
    while time.monotonic() < limite:
        for nome in nomes:
            resposta = enviar_comando(nome, "ping", "PING ")
            if "PING 3 true" not in resposta:
                break
        else:
            return
        time.sleep(0.5)
    raise RuntimeError("Store nao estabilizou")


"""# Falhas"""

"""Funcao que identifica o dono do recurso do pedido 1-5"""
def buscar_dono(nomes):
    recurso = 5
    for nome in nomes:
        estado = enviar_comando(nome, "estado", "FIM_ESTADO")
        for linha in estado.splitlines():
            if linha.startswith(f"ESTADO R{recurso} "):
                dono = int(linha.split()[3]) - 5800
    return dono


"""Funcao que prepara a queda e devolve o numero do processo"""
def preparar_falha(cenario, dono):
    if cenario == "normal":
        return 0
    numero = dono
    if cenario == "propagacao":
        numero = dono % 3 + 1
    nome = f"store{numero}"
    if cenario == "ocioso":
        with open(pasta / "queda.log", "w", encoding="utf-8") as arquivo:
            arquivo.write(f"QUEDA ocioso - {time.time_ns() // 1000000}\n")
        PROCESSOS[nome].kill()
    else:
        enviar_comando(nome, cenario, "ARMADO")
    return numero


"""Funcao que inicia o observador, os tres Stores e os cinco Syncs"""
def iniciar_cluster():
    # o observador sobe primeiro para os Syncs conseguirem conectar nele
    iniciar_processo("observador", 0, "observador")
    esperar_resposta("observador", "OBSERVADOR_PRONTO")
    nomes = []
    for numero in MEMBROS:
        nome = f"store{numero}"
        iniciar_processo("store", numero, nome)
        nomes.append(nome)
    for numero in CLIENTES:
        iniciar_processo("sync", numero, f"sync{numero}")
    for nome in nomes:
        esperar_resposta(nome, "PRONTO")
    for numero in CLIENTES:
        esperar_resposta(f"sync{numero}", "SERVIDOR_PRONTO")
    esperar_cluster(nomes)
    return nomes


"""Funcao que executa uma rodada com processos novos"""
def executar_rodada(cenario):
    nomes = iniciar_cluster()
    dono = buscar_dono(nomes)
    alvo = preparar_falha(cenario, dono)
    for numero in CLIENTES:
        iniciar_processo("cliente", numero, f"cliente{numero}")
    if alvo:
        processo = PROCESSOS[f"store{alvo}"]
        codigo = processo.wait(timeout=90)
        if cenario != "ocioso" and codigo != 33:
            raise RuntimeError("Queda inesperada")
    for numero in CLIENTES:
        codigo = PROCESSOS[f"cliente{numero}"].wait(timeout=150)
        if codigo != 0:
            raise RuntimeError("Cliente interrompido")
    if alvo:
        nomes.remove(f"store{alvo}")
        for nome in nomes:
            enviar_comando(nome, "estado", "FIM_ESTADO")
        iniciar_processo("store", alvo, "retorno")
        esperar_resposta("retorno", "PRONTO")
        nomes.append("retorno")
    esperar_cluster(nomes)
    for nome in nomes:
        estado = enviar_comando(nome, "estado", "FIM_ESTADO")
        with open(pasta / f"{nome}.final", "w", encoding="utf-8") as arquivo:
            arquivo.write(estado)
    mostrar_observador()


"""Funcao que pede ao observador o resumo da rodada"""
def mostrar_observador():
    resposta = enviar_comando("observador", "resumo", "RESUMO")
    linha = resposta[resposta.index("RESUMO"):].splitlines()[0]
    print(f"Observador | {linha}", flush=True)


"""Funcao que encerra so os processos desta rodada"""
def encerrar_processos():
    for processo in PROCESSOS.values():
        if processo.poll() == None:
            processo.kill()
    for processo in PROCESSOS.values():
        processo.wait()
    PROCESSOS.clear()
    ARQUIVOS.clear()


if __name__ == "__main__":
    if len(sys.argv) < 4 or sys.argv[1] != "5":
        sys.exit("Uso: python scripts/executar.py 5 REPETICOES CENARIOS")
    os.environ.update(PEDIDOS_EM_PAR="0", SINCRONOS="2", INTERROMPER_PAR="0")
    os.environ["CLIENTE_SEMENTE"] = "362"
    for repeticao in range(1, int(sys.argv[2]) + 1):
        for cenario in sys.argv[3:]:
            pasta = Path("rodadas") / f"r{sys.argv[1]}-{cenario}-{repeticao}"
            pasta.mkdir(parents=True)
            print(f"Iniciando {pasta}", flush=True)
            try:
                executar_rodada(cenario)
            finally:
                encerrar_processos()
