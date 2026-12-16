import os
import socket
import sys
import time
from pathlib import Path
import executar as teste
from verificar import verificar_rodada

BACKUPS = {"sem": (0, 0), "simples": (1, 0), "duplo": (2, 0), "assincrono": (0, 2)}
CARGAS = ["1-5", "3-5", "5-5", "10-5", "10-10"]


"""Funcao que mostra o contador de cada recurso e salva o historico"""
def mostrar_estado(nomes, etapa):
    print(f"\n{etapa.upper()}   membros ativos {nomes}")
    print("RECURSO    CONTADOR    DONO")
    for nome in nomes:
        estado = teste.enviar_comando(nome, "estado", "FIM_ESTADO")
        with open(teste.pasta / f"{nome}.{etapa}", "w", encoding="utf-8") as arquivo:
            arquivo.write(estado)
        if nome != nomes[0]:
            continue
        for linha in estado.splitlines():
            if not linha.startswith("ESTADO "):
                continue
            _, recurso, particao, porta, historico = linha.split()
            contador = historico.count(",")
            dono = int(porta) - 5800
            print(f"{recurso:10} {contador:8}    Store {dono}", flush=True)


"""Funcao que repete um pedido confirmado no mesmo Sync"""
def repetir_pedido():
    texto = teste.ler_log("cliente1")
    if "FIM 1-5 " not in texto:
        raise RuntimeError("O pedido 1-5 ainda nao foi confirmado")
    for linha in texto.splitlines():
        if linha.startswith("SORTEIO 1-5 "):
            recurso = linha.split()[2]
            break
    with socket.create_connection(("127.0.0.1", 6001), timeout=20) as conexao:
        mensagem = f"WRITE 1-5 {recurso}\n"
        conexao.sendall(mensagem.encode())
        with conexao.makefile("r", encoding="utf-8") as entrada:
            resposta = entrada.readline().strip()
    if resposta != "COMMITTED 1-5":
        raise RuntimeError(resposta)
    with open(teste.pasta / "repeticao.log", "w", encoding="utf-8") as arquivo:
        arquivo.write(f"ENVIO 1-5 2 {recurso}\nRESPOSTA {resposta}\n")
    return recurso


"""Funcao que derruba o dono do recurso e opcionalmente outro membro"""
def derrubar_membros(nomes, recurso, cenario):
    if cenario == "normal":
        return []
    estado = teste.ler_log(nomes[0])
    for linha in estado.splitlines():
        if linha.startswith(f"ESTADO {recurso} "):
            dono = int(linha.split()[3]) - 5800
    alvos = [dono]
    if cenario == "dupla":
        alvos.append(dono % 3 + 1)
    instante = time.time_ns() // 1000000
    with open(teste.pasta / "queda.log", "w", encoding="utf-8") as arquivo:
        arquivo.write(f"QUEDA {cenario} 1-5 {instante} {alvos}\n")
    for numero in alvos:
        nome = f"store{numero}"
        teste.PROCESSOS[nome].kill()
        nomes.remove(nome)
    for numero in alvos:
        teste.PROCESSOS[f"store{numero}"].wait()
    return alvos


"""Funcao que executa os pedidos em duas etapas para comparar os historicos"""
def executar_carga(nomes, clientes, cenario):
    for numero in range(1, clientes + 1):
        teste.iniciar_processo("cliente", numero, f"cliente{numero}")
    for numero in range(1, clientes + 1):
        teste.esperar_resposta(f"cliente{numero}", "PAUSADO")
    recurso = repetir_pedido()
    mostrar_estado(nomes, "antes")
    alvos = derrubar_membros(nomes, recurso, cenario)
    for numero in range(1, clientes + 1):
        entrada = teste.PROCESSOS[f"cliente{numero}"].stdin
        entrada.write("\n")
        entrada.flush()
    for numero in range(1, clientes + 1):
        codigo = teste.PROCESSOS[f"cliente{numero}"].wait(timeout=180)
        if codigo != 0:
            raise RuntimeError("Cliente interrompido")
    mostrar_estado(nomes, "depois")
    for numero in alvos:
        nome = f"retorno{numero}"
        teste.iniciar_processo("store", numero, nome)
        teste.esperar_resposta(nome, "PRONTO")
        nomes.append(nome)
    teste.esperar_cluster(nomes)
    mostrar_estado(nomes, "final")


"""Funcao que configura a quantidade de recursos, clientes e copias"""
def executar_experimento(carga, perfil, cenario, repeticao):
    recursos, clientes = carga.split("-")
    sincronos, assincronos = BACKUPS[perfil]
    os.environ["TOTAL_R"] = recursos
    os.environ["SINCRONOS"] = str(sincronos)
    os.environ["ASSINCRONOS"] = str(assincronos)
    os.environ["SORTEAR"] = "1"
    os.environ["PAUSA"] = "1"
    os.environ["CLIENTE_SEMENTE"] = "362"
    teste.pasta = Path("rodadas") / f"r{recursos}-c{clientes}-{perfil}-{cenario}-{repeticao}"
    teste.pasta.mkdir(parents=True)
    print(f"Iniciando {teste.pasta}", flush=True)
    try:
        nomes = teste.iniciar_cluster()
        executar_carga(nomes, int(clientes), cenario)
        verificar_rodada(teste.pasta, 1)
    finally:
        teste.encerrar_processos()


if __name__ == "__main__":
    repeticao = sys.argv[1]
    for carga in CARGAS:
        executar_experimento(carga, "duplo", "normal", repeticao)
    for perfil in BACKUPS:
        executar_experimento("5-5", perfil, "dono", repeticao)
    executar_experimento("5-5", "duplo", "dupla", repeticao)
