"""Painel web do TP3: roda os experimentos e mostra as rodadas no navegador.

Uso (na raiz do repositório, já compilado):
    python3 scripts/painel.py          # abre em http://127.0.0.1:8362
"""
import json
import math
import os
import re
import signal
import statistics
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))
from verificar import calcular_tempos, contar_efeitos, ler_eventos, ler_historico  # noqa: E402

PORTA = int(os.environ.get("PAINEL_PORTA", "8362"))
CENARIOS = ["normal", "ocioso", "recebido", "propagacao"]
PASTAS_GRAVADAS = ["resultados/com-observador", "resultados/cinco-r", "resultados/versao-simples"]

trabalho = {"processo": None, "nome": "", "saida": "", "codigo": None, "inicio": 0.0}
trava = threading.Lock()


"""# Execucao dos scripts"""

"""Funcao que monta o comando de cada botao"""
def montar_comando(acao, dados):
    py = sys.executable
    if acao == "compilar":
        fontes = sorted(p.relative_to(RAIZ).as_posix() for p in (RAIZ / "src").glob("*.java"))
        return ["javac", "-encoding", "UTF-8", "-cp", "lib/*", "-d", "bin", *fontes], "Compilar"
    if acao == "testar":
        return [py, "-u", "scripts/testar.py"], "Testes do verificador"
    if acao == "cenarios":
        cenarios = [c for c in dados.get("cenarios", []) if c in CENARIOS]
        repeticoes = max(1, min(5, int(dados.get("repeticoes", 1))))
        if not cenarios:
            raise ValueError("Escolha pelo menos um cenário")
        return ([py, "-u", "scripts/executar.py", "5", str(repeticoes), *cenarios],
                f"Cenários {', '.join(cenarios)} × {repeticoes}")
    if acao == "pares":
        return [py, "-u", "scripts/pares.py"], "Pedidos com dois Rs"
    if acao == "backups":
        return [py, "-u", "scripts/experimentos.py"], "Sem backup × dois backups"
    raise ValueError("Ação desconhecida")


"""Funcao que le a saida do processo enquanto ele roda"""
def acompanhar(processo):
    for linha in processo.stdout:
        with trava:
            trabalho["saida"] += linha
    processo.wait()
    with trava:
        trabalho["codigo"] = processo.returncode
        trabalho["saida"] += f"\n— terminou com código {processo.returncode} em {time.time() - trabalho['inicio']:.0f} s —\n"


"""Funcao que inicia um script, um por vez"""
def iniciar(acao, dados):
    with trava:
        if trabalho["processo"] and trabalho["processo"].poll() is None:
            raise ValueError("Já tem um script rodando. Espere ou clique em Parar.")
        comando, nome = montar_comando(acao, dados)
        if acao in ("pares", "backups"):
            for pasta in (RAIZ / "rodadas").glob("r5-pares-*" if acao == "pares" else "r5-backup-*"):
                raise ValueError(f"A pasta {pasta.relative_to(RAIZ)} já existe. Clique em Arquivar rodadas antes.")
        processo = subprocess.Popen(comando, cwd=RAIZ, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, bufsize=1, start_new_session=True)
        trabalho.update(processo=processo, nome=nome, saida=f"$ {' '.join(comando)}\n", codigo=None, inicio=time.time())
    threading.Thread(target=acompanhar, args=(processo,), daemon=True).start()


"""Funcao que para o script; Ctrl+C deixa o executar.py encerrar os processos Java dele"""
def parar():
    processo = trabalho["processo"]
    if not processo or processo.poll() is not None:
        return
    # no windows nao existe grupo de processos, encerra o script e os java que ele abriu
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(processo.pid), "/T", "/F"], capture_output=True)
        return
    os.killpg(processo.pid, signal.SIGINT)
    for _ in range(100):
        if processo.poll() is not None:
            return
        time.sleep(0.1)
    os.killpg(processo.pid, signal.SIGKILL)


"""Funcao que move as rodadas para laboratorio/ (ignorado pelo git)"""
def arquivar():
    origem = RAIZ / "rodadas"
    if trabalho["processo"] and trabalho["processo"].poll() is None:
        raise ValueError("Pare o script antes de arquivar")
    if not origem.exists() or not any(origem.iterdir()):
        return "Nada para arquivar"
    destino = RAIZ / "laboratorio" / time.strftime("rodadas-%Y%m%d-%H%M%S")
    destino.parent.mkdir(exist_ok=True)
    origem.rename(destino)
    return f"Movido para {destino.relative_to(RAIZ)}"


"""# Leitura das rodadas"""

"""Funcao que lista as pastas de rodada"""
def listar_rodadas():
    grupos = []
    def pastas(base):
        caminho = RAIZ / base
        if not caminho.exists():
            return []
        return [p for p in sorted(caminho.iterdir()) if p.is_dir() and (p / "cliente1.log").exists()]
    grupos.append({"grupo": "Rodadas de agora", "dica": "pasta rodadas/", "itens": [p.relative_to(RAIZ).as_posix() for p in pastas("rodadas")]})
    lab = RAIZ / "laboratorio"
    if lab.exists():
        for sub in sorted(lab.iterdir(), reverse=True):
            itens = [p.relative_to(RAIZ).as_posix() for p in pastas(sub.relative_to(RAIZ))]
            if itens:
                try:
                    data = time.strptime(sub.name, "rodadas-%Y%m%d-%H%M%S")
                    nome = time.strftime("Arquivo de %d/%m às %H:%M", data)
                except ValueError:
                    nome = f"Arquivo {sub.name}"
                grupos.append({"grupo": nome, "dica": f"laboratorio/{sub.name}", "itens": itens})
    for base in PASTAS_GRAVADAS:
        nome = {"resultados/com-observador": "Com observador", "resultados/cinco-r": "Bateria oficial · slides", "resultados/versao-simples": "Sem backup × 2 backups · slide 14"}.get(base, base)
        grupos.append({"grupo": nome, "dica": base, "itens": [p.relative_to(RAIZ).as_posix() for p in pastas(base)]})
    return grupos


"""Funcao que aceita so pastas de rodada dentro do repositorio"""
def pasta_segura(caminho):
    pasta = (RAIZ / caminho).resolve()
    permitidas = [RAIZ / "rodadas", RAIZ / "laboratorio", *(RAIZ / p for p in PASTAS_GRAVADAS)]
    if not any(pasta.is_relative_to(p.resolve()) for p in permitidas) or not pasta.is_dir():
        raise ValueError("Pasta inválida")
    return pasta


"""Funcao que resume uma rodada sem alterar nenhum arquivo"""
def resumir(pasta):
    recursos = ler_historico(pasta, 5)
    confirmados, latencias, instantes, reenvios, queda = ler_eventos(pasta)
    por_id = 2 if "-pares-" in pasta.name else 1
    perdas = extras = None
    if recursos is not None:
        efeitos = contar_efeitos(recursos)
        perdas = sorted(p for p in set(confirmados) if efeitos.get(p, 0) < por_id)
        extras = sum(max(0, n - por_id) for n in efeitos.values())
    mediana = p95 = None
    if latencias:
        latencias.sort()
        mediana = statistics.median(latencias)
        p95 = latencias[math.ceil(len(latencias) * 0.95) - 1]
    intervalo, recuperacao = calcular_tempos(instantes, queda)

    donos, finais = {}, []
    for arquivo in sorted(pasta.glob("*.final")):
        finais.append(arquivo.name)
        for linha in arquivo.read_text(encoding="utf-8", errors="replace").splitlines():
            if linha.startswith("ESTADO "):
                _, recurso, particao, porta, _ = linha.split()
                donos[recurso] = {"particao": particao, "store": int(porta) - 5800}

    quem_caiu = None
    for arquivo in sorted(pasta.glob("*.log")):
        texto = arquivo.read_text(encoding="utf-8", errors="replace")
        if "QUEDA " in texto:
            linha = next(l for l in texto.splitlines() if l.startswith("QUEDA "))
            quem_caiu = {"arquivo": arquivo.name, "linha": linha}
            break

    observador = None
    obs = pasta / "observador.log"
    if obs.exists():
        resumo = [l for l in obs.read_text(encoding="utf-8", errors="replace").splitlines() if l.startswith("RESUMO ")]
        if resumo:
            observador = dict(p.split("=") for p in resumo[-1].split()[1:])
        observador = observador or {}
        observador["violacoes"] = sum(1 for l in obs.read_text(encoding="utf-8", errors="replace").splitlines()
                                      if l.startswith("VIOLACAO"))

    arquivos = sorted(p.name for p in pasta.iterdir() if p.suffix in (".log", ".final", ".csv"))
    return {
        "nome": pasta.name, "caminho": pasta.relative_to(RAIZ).as_posix(),
        "confirmados": len(set(confirmados)), "reenvios": reenvios,
        "perdas": perdas, "extras": extras, "copias_iguais": recursos is not None,
        "mediana": mediana, "p95": p95, "intervalo": intervalo, "recuperacao": recuperacao,
        "recursos": {r: (h.split(",") if h else []) for r, h in (recursos or {}).items()},
        "donos": donos, "finais": finais, "queda": quem_caiu, "observador": observador,
        "arquivos": arquivos, "por_id": por_id, "historia": historia_do_pedido(pasta),
    }


"""Funcao que junta, processo por processo, o que cada um registrou sobre o pedido 1-5"""
def historia_do_pedido(pasta, pedido="1-5"):
    ordem = ["cliente1.log", "sync1.log", "store1.log", "store2.log", "store3.log", "retorno.log"]
    passos = []
    for nome in ordem:
        arquivo = pasta / nome
        if not arquivo.exists():
            continue
        for linha in arquivo.read_text(encoding="utf-8", errors="replace").splitlines():
            if linha.startswith(("ESTADO", "FIM ")):
                continue
            chave = f" {pedido} " in f" {linha} " or f"request_id={pedido}" in linha
            erro_sync = nome.startswith("sync") and ("backup acks" in linha or "Indeterminate" in linha)
            if chave or erro_sync:
                passos.append({"arquivo": nome, "linha": linha[:220]})
    return passos[:60]


"""Funcao que resume todas as rodadas de uma pasta para a visao geral"""
def visao_geral(base):
    pasta = pasta_segura(base) if base != "rodadas" else RAIZ / "rodadas"
    linhas = []
    if not pasta.exists():
        return linhas
    for sub in sorted(pasta.iterdir()):
        if sub.is_dir() and (sub / "cliente1.log").exists():
            r = resumir(sub)
            linhas.append({k: r[k] for k in ("nome", "caminho", "confirmados", "reenvios", "extras", "mediana", "p95",
                                             "intervalo", "recuperacao", "copias_iguais", "observador")}
                          | {"perdas": None if r["perdas"] is None else len(r["perdas"])})
    return linhas


"""Funcao que le um arquivo da rodada, com filtro opcional"""
def ler_arquivo(pasta, nome, filtro):
    arquivo = (pasta / nome).resolve()
    if arquivo.parent != pasta or not arquivo.is_file():
        raise ValueError("Arquivo inválido")
    linhas = arquivo.read_text(encoding="utf-8", errors="replace").splitlines()
    total = len(linhas)
    if filtro:
        linhas = [l for l in linhas if filtro in l]
    return {"linhas": linhas[:1500], "total": total, "mostradas": min(len(linhas), 1500), "filtradas": len(linhas)}


"""# Acompanhamento ao vivo"""

vivo = {"pasta": None, "inicio": 0.0, "offsets": {}, "eventos": [], "obs": {}, "obs_entradas": 0, "obs_violacoes": 0, "donos": {}, "caido": 0}
trava_vivo = threading.Lock()


"""Funcao que acha a rodada que esta sendo escrita agora"""
def rodada_atual():
    base = RAIZ / "rodadas"
    if not base.exists():
        return None
    pastas = [p for p in base.iterdir() if p.is_dir()]
    return max(pastas, key=lambda p: p.stat().st_mtime) if pastas else None


"""Funcao que traduz uma linha nova de log em evento para o painel, ou None"""
def evento(nome, linha):
    proc = nome.replace(".log", "")
    if nome == "observador.log":
        return None
    # dos pedidos normais so interessa o 1-5
    if linha.startswith(("COMMITTED", "REPETIDO")) and not re.search(r"[ =]1-5( |$)", linha):
        return None
    regras = [
        ("COMMITTED", "ok"), ("DESCONHECIDO", "aviso"), ("QUEDA", "queda"), ("ARMADO", "aviso"),
        ("REPETIDO", "ok"), ("PAR_INTERROMPIDO", "aviso"), ("backup acks", "aviso"),
        ("Indeterminate", "aviso"), ("SERVIDOR_PRONTO", "info"), ("PAR ", "info"),
    ]
    if linha.startswith("PRONTO") or linha.startswith("RESUMO"):
        return {"proc": proc, "tipo": "info", "linha": linha[:200]}
    if linha.startswith("APLICADO") and "copia=false" in linha and " 1-5 " in linha:
        return {"proc": proc, "tipo": "ok", "linha": linha[:200]}
    for chave, tipo in regras:
        if chave in linha:
            return {"proc": proc, "tipo": tipo, "linha": linha[:200]}
    return None


"""Funcao que da a ordem dos acontecimentos de uma queda, os logs nao tem hora em toda linha"""
def ordem_evento(linha, rodada):
    gravou = 7 if "recebido" in rodada else 2
    if "pares" in rodada and linha.startswith("APLICADO R2"):
        gravou = 8.5 if "interrupcao" in rodada else 2.5
    ordem = [("PRONTO", 0), ("ARMADO", 1), ("APLICADO", gravou), ("QUEDA", 3), ("PAR_INTERROMPIDO", 3),
             ("DESCONHECIDO", 4), ("backup acks", 5), ("Indeterminate", 5), ("DONO", 6), ("REPETIDO", 8), ("COMMITTED", 9), ("RESUMO", 10)]
    for chave, posicao in ordem:
        if chave in linha:
            return posicao
    return 2


"""Funcao que le so o que foi escrito desde a ultima consulta"""
def ler_novo(arquivo):
    inicio = vivo["offsets"].get(arquivo.name, 0)
    tamanho = arquivo.stat().st_size
    if tamanho <= inicio:
        return []
    with open(arquivo, "rb") as f:
        f.seek(inicio)
        bloco = f.read(tamanho - inicio)
    corte = bloco.rfind(b"\n")
    if corte < 0:
        return []
    vivo["offsets"][arquivo.name] = inicio + corte + 1
    return bloco[:corte].decode("utf-8", "replace").splitlines()


"""Funcao que monta o retrato da rodada em andamento"""
def ao_vivo():
    with trava_vivo:
        pasta = rodada_atual()
        if pasta is None:
            return {"pasta": None}
        # a pasta pode ter o mesmo nome da rodada anterior, por isso olha o inicio tambem
        if vivo["pasta"] != pasta or vivo["inicio"] != trabalho["inicio"]:
            vivo.update(pasta=pasta, inicio=trabalho["inicio"], offsets={}, eventos=[], obs={}, obs_entradas=0, obs_violacoes=0, donos={}, caido=0)
        agora = time.time()
        novos = []
        for arquivo in sorted(pasta.glob("*.log")):
            for linha in ler_novo(arquivo):
                if arquivo.name == "observador.log":
                    partes = linha.split()
                    if linha.startswith("OBS ") and len(partes) >= 5:
                        evento_obs, recurso, pedido = partes[1], partes[2], partes[3]
                        ativos = int(partes[4].split("=")[1])
                        antes = vivo["obs"].get(recurso, {"maximo": 0, "entradas": 0})
                        vivo["obs"][recurso] = {"ativos": ativos, "pedido": pedido if evento_obs == "BEGIN" else "",
                                                "maximo": max(antes["maximo"], ativos),
                                                "entradas": antes["entradas"] + (evento_obs == "BEGIN")}
                        if evento_obs == "BEGIN":
                            vivo["obs_entradas"] += 1
                    elif linha.startswith("VIOLACAO"):
                        vivo["obs_violacoes"] += 1
                        novos.append({"proc": "observador", "tipo": "queda", "linha": linha, "t": agora})
                    continue
                # dono de cada R, pelo estado dos Stores e pelo que o Sync viu ao gravar
                if linha.startswith("QUEDA"):
                    achou = re.match(r"store(\d)", arquivo.name)
                    vivo["caido"] = int(achou[1]) if achou else vivo["donos"].get("R5", 0)
                dono = re.match(r"(?:ESTADO|ACQUIRE) (R\d) .*?\b580([123])\b", linha)
                recurso, numero = (dono[1], int(dono[2])) if dono else (None, 0)
                # quem grava com copia=false e o dono, mesmo antes de o Sync saber
                gravou = re.match(r"APLICADO (R\d) .*copia=false", linha)
                achou = re.match(r"store(\d)", arquivo.name)
                if gravou and achou:
                    recurso, numero = gravou[1], int(achou[1])
                # linha antiga pode apontar pro Store que ja caiu
                if numero and (numero != vivo["caido"] or (pasta / "retorno.log").exists()):
                    anterior = vivo["donos"].get(recurso)
                    vivo["donos"][recurso] = numero
                    if recurso == "R5" and anterior == vivo["caido"] != numero and anterior:
                        novos.append({"proc": "R5", "tipo": "ok", "linha": f"DONO R5 {numero}", "t": agora})
                ev = evento(arquivo.name, linha)
                if ev:
                    ev["t"] = agora
                    novos.append(ev)
        # linhas lidas juntas vem por arquivo, aqui ficam na ordem em que as coisas acontecem
        for ev in sorted(novos, key=lambda e: ordem_evento(e["linha"], pasta.name)):
            ev["s"] = round(agora - trabalho["inicio"]) if trabalho["inicio"] else None
            vivo["eventos"].append(ev)
        vivo["eventos"] = vivo["eventos"][-200:]

        processos = {}
        def texto(nome):
            arquivo = pasta / f"{nome}.log"
            return arquivo.read_text(encoding="utf-8", errors="replace") if arquivo.exists() else None
        queda_ocioso = (pasta / "queda.log").exists()
        for n in (1, 2, 3):
            t = texto(f"store{n}")
            if t is None: estado = "parado"
            elif "QUEDA" in t: estado = "caiu"
            elif "ARMADO" in t: estado = "armado"
            elif "PRONTO" in t: estado = "pronto"
            else: estado = "subindo"
            processos[f"store{n}"] = estado
        t = texto("retorno")
        processos["retorno"] = "parado" if t is None else ("pronto" if "PRONTO" in t else "subindo")
        if queda_ocioso:
            linha = (pasta / "queda.log").read_text(encoding="utf-8", errors="replace")
            processos["queda_ocioso"] = linha.strip()
            # quem foi desligado era o dono do R5 no primeiro estado
            primeiro = re.search(r"ESTADO R5 \d+ 580([123])", texto("store1") or "")
            if primeiro:
                processos[f"store{primeiro[1]}"] = "caiu"
        for n in range(1, 6):
            t = texto(f"sync{n}")
            processos[f"sync{n}"] = "parado" if t is None else ("pronto" if "SERVIDOR_PRONTO" in t else "subindo")
        t = texto("observador")
        processos["observador"] = "parado" if t is None else ("pronto" if "OBSERVADOR_PRONTO" in t else "subindo")

        clientes = []
        for n in range(1, 6):
            t = texto(f"cliente{n}")
            if t is None:
                clientes.append({"n": n, "estado": "parado", "ok": 0, "reenvios": 0, "ultimo": ""})
                continue
            linhas = t.splitlines()
            ok = sum(1 for l in linhas if l.startswith("COMMITTED"))
            reenvios = sum(1 for l in linhas if l.startswith("DESCONHECIDO"))
            envios = [l for l in linhas if l.startswith("ENVIO")]
            esperando = bool(envios) and (not linhas[-1].startswith(("COMMITTED", "FIM")))
            estado = "terminou" if ok >= 10 else ("esperando" if esperando else "rodando")
            clientes.append({"n": n, "estado": estado,
                             "ok": ok, "reenvios": reenvios, "ultimo": envios[-1].split()[1] if envios else ""})

        finais = sorted(p.name for p in pasta.glob("*.final"))
        obs_txt = texto("observador") or ""
        if "RESUMO" in obs_txt: fase = 6
        elif finais: fase = 5
        elif processos["retorno"] != "parado": fase = 4
        elif any(c["estado"] != "parado" for c in clientes): fase = 3
        elif any(v == "armado" for v in processos.values()) or queda_ocioso: fase = 2
        elif all(processos[f"sync{n}"] == "pronto" for n in range(1, 6)): fase = 1
        else: fase = 0

        return {"pasta": pasta.relative_to(RAIZ).as_posix(), "nome": pasta.name, "fase": fase, "processos": processos,
                "clientes": clientes, "finais": finais, "donos": vivo["donos"],
                "observador": {"rs": vivo["obs"], "entradas": vivo["obs_entradas"], "violacoes": vivo["obs_violacoes"]},
                "eventos": vivo["eventos"], "agora": agora}


"""Funcao que conta quantas rodadas o script atual ja fez"""
def progresso():
    saida = trabalho["saida"]
    feitas = saida.count("Observador | RESUMO")
    iniciadas = saida.count("Iniciando ")
    comando = saida.splitlines()[0] if saida else ""
    total = None
    partes = comando.split()
    if "executar.py" in comando:
        try:
            i = partes.index("scripts/executar.py")
            total = int(partes[i + 2]) * len(partes[i + 3:])
        except (ValueError, IndexError):
            pass
    elif "pares.py" in comando:
        total = 2
    elif "experimentos.py" in comando:
        total = 2
    return {"feitas": feitas, "iniciadas": iniciadas, "total": total}


"""# Servidor"""

class Painel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def responder(self, dados, status=200, tipo="application/json"):
        corpo = dados.encode() if isinstance(dados, str) else json.dumps(dados, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", tipo + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == "/":
                pagina = (Path(__file__).parent / "painel.html").read_text(encoding="utf-8")
                return self.responder(pagina, tipo="text/html")
            if url.path == "/api/estado":
                p = trabalho["processo"]
                return self.responder({
                    "rodando": bool(p and p.poll() is None), "nome": trabalho["nome"], "codigo": trabalho["codigo"],
                    "segundos": round(time.time() - trabalho["inicio"]) if trabalho["inicio"] else 0,
                    "rodadas": listar_rodadas(), "existe_rodadas": (RAIZ / "rodadas").exists(),
                    "compilado": (RAIZ / "bin" / "Main.class").exists()})
            if url.path == "/api/saida":
                de = int(q.get("de", 0))
                with trava:
                    return self.responder({"texto": trabalho["saida"][de:], "fim": len(trabalho["saida"])})
            if url.path == "/api/rodada":
                return self.responder(resumir(pasta_segura(q["caminho"])))
            if url.path == "/api/vivo":
                return self.responder({"rodada": ao_vivo(), "progresso": progresso(),
                                       "rodando": bool(trabalho["processo"] and trabalho["processo"].poll() is None)})
            if url.path == "/api/visao":
                return self.responder(visao_geral(q["base"]))
            if url.path == "/api/arquivo":
                return self.responder(ler_arquivo(pasta_segura(q["caminho"]), q["nome"], q.get("filtro", "")))
            self.responder({"erro": "não encontrado"}, 404)
        except (ValueError, KeyError) as erro:
            self.responder({"erro": str(erro)}, 400)

    def do_POST(self):
        tamanho = int(self.headers.get("Content-Length", 0))
        dados = json.loads(self.rfile.read(tamanho) or b"{}")
        try:
            if self.path == "/api/rodar":
                iniciar(dados.get("acao"), dados)
                return self.responder({"ok": True})
            if self.path == "/api/parar":
                threading.Thread(target=parar, daemon=True).start()
                return self.responder({"ok": True})
            if self.path == "/api/arquivar":
                return self.responder({"ok": True, "mensagem": arquivar()})
            self.responder({"erro": "não encontrado"}, 404)
        except (ValueError, OSError) as erro:
            self.responder({"erro": str(erro)}, 400)



if __name__ == "__main__":
    servidor = ThreadingHTTPServer(("127.0.0.1", PORTA), Painel)
    print(f"Painel em http://127.0.0.1:{PORTA}  (Ctrl+C para sair)", flush=True)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        parar()
