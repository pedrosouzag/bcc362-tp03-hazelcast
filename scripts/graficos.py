import csv
import html
import sys

MEDIDAS = {
    "mediana_ms": "Latência mediana em ms",
    "p95_ms": "Latência p95 em ms",
    "perdas": "Pedidos confirmados que sumiram",
    "reenvios": "Reenvios, incluindo o proposital",
    "recuperacao_ms": "Tempo até a próxima confirmação em ms"
}


"""Funcao que cria uma barra para cada rodada"""
def criar_grafico(rodadas, medida):
    maior = 1
    for rodada in rodadas:
        if rodada[medida] in ("-", "?"):
            continue
        valor = float(rodada[medida])
        maior = max(maior, valor)

    titulo = MEDIDAS[medida]
    grafico = f"<section><h2>{titulo}</h2>"
    for rodada in rodadas:
        if rodada[medida] in ("-", "?"):
            continue
        nome = html.escape(rodada["rodada"])
        valor = float(rodada[medida])
        largura = 100 * valor / maior
        grafico += f"<div><span>{nome}</span><i><b style='width:{largura}%'></b></i>{valor:g}</div>"
    return grafico + "</section>"


"""Funcao que salva os graficos para abrir no navegador"""
def escrever_graficos(caminho):
    with open(caminho, encoding="utf-8-sig") as arquivo:
        rodadas = list(csv.DictReader(arquivo))

    with open("resultados/graficos.html", "w", encoding="utf-8") as arquivo:
        arquivo.write("""<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>TP3 • Recursos e replicação</title>
<style>
body{font:16px system-ui;color:#173847;background:#f8f7ef;max-width:1100px;margin:auto;padding:25px}
h1{font-size:40px;letter-spacing:-1px}h2{font-size:20px}p{max-width:82ch;line-height:1.6}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,480px),1fr));gap:30px}
section{border-top:2px solid #173847;break-inside:avoid}
div{display:grid;grid-template-columns:210px 1fr 50px;align-items:center;gap:8px;margin:10px 0;font:13px monospace}
i,b{display:block;height:12px;background:#e1e4da}b{background:#087668}
section:nth-child(3) b{background:#b64825}
</style><header>BCC362 / SISTEMAS DISTRIBUÍDOS / TP3</header>
<h1>Recursos e replicação</h1>
<p>O nome de cada rodada indica quantos recursos (r) e clientes (c) participaram,
o perfil de backup, o cenário e a repetição. Cada cliente enviou dez pedidos.</p>
<p>Os perfis sem, simples e duplo usam zero, uma e duas cópias síncronas.
O perfil assíncrono usa duas cópias assíncronas. No cenário dono cai um membro.
No cenário dupla caem dois.</p>
<p>As latências incluem a primeira sessão. A recuperação mede da queda até a primeira
confirmação seguinte, que pode vir de outro recurso. Cada barra mostra uma rodada.</p><main>""")
        for medida in MEDIDAS:
            grafico = criar_grafico(rodadas, medida)
            arquivo.write(grafico)
        arquivo.write("</main></html>")


if __name__ == "__main__":
    escrever_graficos(sys.argv[1])
