import os
from pathlib import Path

import executar as teste
from verificar import verificar_rodada


# Funcao que compara a queda do dono com e sem backup sincrono
def comparar_backups():
    os.environ.update(PEDIDOS_EM_PAR="0", INTERROMPER_PAR="0", CLIENTE_SEMENTE="362")
    for quantidade in (0, 2):
        os.environ["SINCRONOS"] = str(quantidade)
        pasta = Path("rodadas") / f"r5-backup-{quantidade}-recebido"
        pasta.mkdir(parents=True)
        teste.pasta = pasta
        print(f"Queda do dono com {quantidade} backups", flush=True)
        try:
            teste.executar_rodada("recebido")
            verificar_rodada(pasta, 1)
        finally:
            teste.encerrar_processos()


if __name__ == "__main__":
    comparar_backups()
