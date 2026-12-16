from pathlib import Path
from tempfile import TemporaryDirectory
from verificar import ler_historico, verificar_pedidos, calcular_tempos


"""Funcao que testa os quatro resultados possiveis de um pedido"""
def testar_pedidos(pasta):
    confirmados = ["1-1", "1-2", "1-3"]
    recursos = {"R1": "1-1,1-2,1-2"}
    resultado = verificar_pedidos(pasta, recursos, confirmados)
    assert resultado == (1, 1, 48)

    # sem leitura final nao da para afirmar que o pedido foi perdido
    resultado = verificar_pedidos(pasta, None, confirmados)
    assert resultado == ("?", "?", 50)


"""Funcao que testa se o verificador percebe uma copia diferente"""
def testar_copias(pasta):
    for numero in range(1, 4):
        with open(pasta / f"store{numero}.final", "w", encoding="utf-8") as arquivo:
            arquivo.write("ESTADO R1 5 5801 1-1,\n")
    assert ler_historico(pasta, 1) == {"R1": "1-1"}
    with open(pasta / "store3.final", "w", encoding="utf-8") as arquivo:
        arquivo.write("ESTADO R1 5 5801 null\n")
    assert ler_historico(pasta, 1) == None


"""Funcao que testa pedidos de dez clientes em recursos diferentes"""
def testar_recursos(pasta):
    recursos = {"R1": "1-1,10-5", "R2": "10-5,6-1"}
    confirmados = ["1-1", "10-5", "6-1", "10-10"]
    resultado = verificar_pedidos(pasta, recursos, confirmados, 10)
    assert resultado == (1, 1, 97)


if __name__ == "__main__":
    with TemporaryDirectory() as caminho:
        testar_pedidos(Path(caminho))
        testar_copias(Path(caminho))
        testar_recursos(Path(caminho))
    assert calcular_tempos([100, 200, 700], 300) == (500, 400)
    print("Testes concluidos")
