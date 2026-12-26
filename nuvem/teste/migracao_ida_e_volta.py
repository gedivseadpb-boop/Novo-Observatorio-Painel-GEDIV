"""Teste real da passagem da base pela Cloudflare (chaves "teste-migracao:" e arquivo de teste no Drive).

Faz o papel do computador (envia um pacote pequeno com o mesmo wrangler) e da nuvem (importa para o Drive),
confere que chegou igual e que nada ficou na Cloudflare, e devolve o arquivo de teste à reserva vazia.
O registro é público: só OK/FALHOU e contagens.
"""
import os
import sqlite3
from contextlib import closing
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "nuvem" / "producao"))
os.environ["GEDIV_ESTADO_NOME"] = "teste-importacao-estado.tar.gz"
os.environ["GEDIV_MIGRACAO_PREFIXO"] = "teste-migracao:"
import estado  # noqa: E402
import migracao  # noqa: E402
import rodar  # noqa: E402
from observatorio.nuvem import cloudflare as CF  # noqa: E402

linhas, ok = [], True


def marca(nome, certo, extra=""):
    global ok
    ok &= bool(certo)
    linhas.append(f"{'OK' if certo else 'FALHOU'} | {nome}{' | ' + extra if extra else ''}")
    print(linhas[-1], flush=True)


rodar._conta_cloudflare()
conta = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
marca("conta da Cloudflare descoberta", conta)
ns = migracao._namespace(conta)
marca("armazenamento do painel encontrado", ns)
migracao.PARTE = 200_000                                  # força mais de uma parte
with tempfile.TemporaryDirectory() as tmp:
    dados = Path(tmp) / "dados"
    dados.mkdir()
    with closing(sqlite3.connect(dados / "observatorio.sqlite3")) as con, con:
        con.execute("CREATE TABLE t (v)")
        con.executemany("INSERT INTO t VALUES (?)", [(os.urandom(48).hex(),) for _ in range(9000)])
    pacote = Path(tmp) / "pacote.tar.gz"
    estado.empacotar(dados, pacote)
    marca("reserva de teste no Drive está vazia", estado.e_reserva(estado.localizar()))
    man = migracao.enviar_do_computador(pacote, ns, CF._wrangler)
    marca("computador enviou em partes (wrangler)", man["partes"] > 1, f"{man['partes']} partes")
    marca("nuvem importou para o Drive", migracao.importar_para_drive() == "IMPORTADA")
    # A Cloudflare pode continuar mostrando uma chave apagada por até 60 segundos (cópias em cache).
    for _ in range(12):
        sumiu = (migracao._valor(conta, ns, migracao._manifesto_chave()) is None
                 and migracao._valor(conta, ns, migracao._parte_chave(0)) is None)
        if sumiu:
            break
        time.sleep(10)
    marca("nada ficou na Cloudflare", sumiu)
    volta = Path(tmp) / "volta"
    estado.baixar(volta)
    with closing(sqlite3.connect(volta / "observatorio.sqlite3")) as con:
        n = con.execute("SELECT COUNT(*) FROM t").fetchone()[0]
    marca("base do Drive igual à enviada", n == 9000, f"{n} linhas")
    marca("segunda leitura não importa de novo", migracao.importar_para_drive() == "SEM_PACOTE")
    reserva = Path(tmp) / "reserva"
    reserva.write_bytes(b"reserva")
    estado.gravar_conteudo(estado.localizar()["id"], reserva)
    marca("arquivo de teste voltou a ser reserva", estado.e_reserva(estado.localizar()))

resumo = os.environ.get("GITHUB_STEP_SUMMARY")
if resumo:
    Path(resumo).write_text("## Passagem da base pela Cloudflare (teste)\n\n" + "\n".join(f"- {l}" for l in linhas) + "\n",
                            encoding="utf-8")
sys.exit(0 if ok else 1)
