"""Entrada única da rodada de janeiro/2026 (cópia de teste).

    python scripts/rodada_teste/rodar_janeiro.py --modo offline --acervo PASTA_PDFS --saida PASTA
    python scripts/rodada_teste/rodar_janeiro.py --modo online  --saida PASTA      (exige GEDIV_PORTA_URL)

Cada etapa e cada caderno ficam registrados em <saida>/provas/etapas.jsonl NO MOMENTO em que começam e terminam
(início, fim, segundos, código de saída, erro sanitizado), e o resumo sai no terminal antes de qualquer saída por erro.
Uma falha nunca vira verde: se algum caderno não for lido, a rodada para antes da conciliação e sai com código 1.
Estados por caderno, separados: coletado → íntegro → lido → conciliado → publicado_em_teste.
Não grava no Drive, não publica, não agenda nada. Nos registros só há contagens, códigos e SHA-256."""
from __future__ import annotations

import argparse, csv, hashlib, json, os, re, shutil, sqlite3, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
PY = sys.executable
_PADROES = [re.compile(r"[A-Z]{2,5}-[A-Z]{2,5}-\d{4}/\d{3,6}"), re.compile(r"\b\d{5,7}-\d\b"),
            re.compile(r"\b\d{6,}\b")]


def sanitizar(texto: str, limite: int = 600) -> str:
    """Erro sem dado pessoal: mascara processo, matrícula e números longos; corta o tamanho."""
    t = texto or ""
    for p in _PADROES:
        t = p.sub("<mascarado>", t)
    t = re.sub(r"/home/[^\s\"']+|/tmp/[^\s\"']+|/root/[^\s\"']+", "<caminho>", t)
    return t[-limite:]


class Registro:
    def __init__(self, pasta: Path):
        pasta.mkdir(parents=True, exist_ok=True)
        self.arq = pasta / "etapas.jsonl"
        self.falhas = 0

    def escrever(self, **ev):
        ev["quando"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self.arq.open("a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n"); f.flush(); os.fsync(f.fileno())
        print("ETAPA " + json.dumps(ev, ensure_ascii=False), flush=True)

    def rodar(self, nome: str, cmd: list[str], saida: Path | None = None, ident: str | None = None,
              aceita: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
        self.escrever(etapa=nome, caderno=ident, evento="inicio")
        t = time.time()
        env = dict(os.environ, PYTHONPATH=str(RAIZ), OMP_THREAD_LIMIT="1")
        r = subprocess.run(cmd, cwd=RAIZ, env=env, capture_output=True, text=True)
        if saida is not None:
            saida.parent.mkdir(parents=True, exist_ok=True); saida.write_text(r.stdout, encoding="utf-8")
        ok = r.returncode in aceita
        self.falhas += 0 if ok else 1
        self.escrever(etapa=nome, caderno=ident, evento="fim", codigo=r.returncode, ok=ok,
                      segundos=round(time.time() - t, 1), erro=None if ok else sanitizar(r.stderr or r.stdout))
        return r


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def preparar_online(reg: Registro, coleta: Path, destino: Path) -> list[dict]:
    """Copia do acervo do coletor (nomes por SHA) para a pasta de leitura com o NOME DA URL OFICIAL e a data da
    listagem — a causa do 'log mudo' de 20/12 foi copiar com o nome por SHA (o leitor recusava sem data no nome)."""
    c = sqlite3.connect(coleta / "observatorio.sqlite3")
    linhas = c.execute("SELECT p.url, p.data_publicacao, p.sha256, a.caminho FROM publicacao p JOIN arquivo a "
                       "ON a.sha256 = p.sha256 WHERE p.sha256 IS NOT NULL ORDER BY p.data_publicacao, p.url").fetchall()
    cad = []
    for url, data, sha, caminho in linhas:
        nome = url.rstrip("/").removesuffix("/view").rsplit("/", 1)[-1]
        origem = coleta / "acervo" / caminho if not Path(caminho).is_absolute() else Path(caminho)
        if not origem.exists():
            origem = next((coleta / "acervo").rglob(f"{sha}.pdf"), origem)
        shutil.copy2(origem, destino / nome)
        cad.append({"arquivo": nome, "sha256": sha, "data": data, "url": url.removesuffix("/view"), "coletado": True})
    return cad


def preparar_offline(acervo: Path, destino: Path) -> list[dict]:
    from observatorio.coleta.fontes import data_do_nome
    cad = []
    for f in sorted(acervo.glob("*.pdf")):
        shutil.copy2(f, destino / f.name)
        d = data_do_nome(f.name)
        cad.append({"arquivo": f.name, "sha256": _sha(f), "data": d.isoformat() if d else None,
                    "url": "https://auniao.pb.gov.br/servicos/doe/2026/janeiro/" + f.name, "coletado": None})
    return cad


def integro(p: Path) -> tuple[bool, int | None]:
    b = p.read_bytes()
    if not (b[:5] == b"%PDF-" and b"%%EOF" in b[-2048:]):
        return False, None
    try:
        from pypdf import PdfReader
        return True, len(PdfReader(str(p)).pages)
    except Exception:  # noqa: BLE001
        return False, None


def estados_finais(cad: list[dict], dados: Path, painel_csv: Path | None) -> list[dict]:
    con = sqlite3.connect(dados / "observatorio.sqlite3")
    lidos = {s: st for s, st in con.execute("SELECT sha256, situacao FROM leitura")}
    conc = {s for (s,) in con.execute("SELECT DISTINCT d.sha256 FROM decisao d JOIN consenso c ON c.decisao_id = d.id")} \
        if con.execute("SELECT name FROM sqlite_master WHERE name='consenso'").fetchone() else set()
    no_painel = set()
    if painel_csv and painel_csv.exists():
        for r in csv.DictReader(painel_csv.open(encoding="utf-8-sig"), delimiter=";"):
            no_painel.add(r.get("url", "").rsplit("/", 1)[-1].split("#")[0])
    out = []
    for c in cad:
        out.append({"caderno_id": c["sha256"][:16], "arquivo": c["arquivo"], "data": c["data"],
                    "coletado": c["coletado"], "integro": c["integro"], "paginas": c["paginas"],
                    "lido": lidos.get(c["sha256"]), "conciliado": c["sha256"] in conc,
                    "publicado_em_teste": c["arquivo"] in no_painel})
    return out


def principal(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modo", choices=("online", "offline"), required=True)
    ap.add_argument("--acervo", help="pasta com os PDFs lacrados (modo offline)")
    ap.add_argument("--saida", required=True)
    ap.add_argument("--so-leitura", action="store_true", help="para depois da leitura (teste rápido)")
    ap.add_argument("--oficial", help="planilha do painel oficial (privada; opcional) para o placar por edição")
    ap.add_argument("--matriz", help="matriz das 31 datas (opcional) para as lacunas de cobertura")
    ap.add_argument("--referencia", default=str(RAIZ / "scripts" / "rodada_teste" / "referencia"),
                    help="pasta com as contagens da auditoria independente (padrão: a versionada no repositório)")
    a = ap.parse_args(argv)
    S = Path(a.saida); P = S / "provas"; dados = S / "dados"; leitura = S / "cadernos"
    for d in (P, dados, leitura):
        d.mkdir(parents=True, exist_ok=True)
    reg = Registro(P)
    reg.escrever(etapa="rodada", evento="inicio", modo=a.modo, commit=_commit())

    # 1. coleta (só online)
    if a.modo == "online":
        if not os.environ.get("GEDIV_PORTA_URL"):
            reg.escrever(etapa="coleta", evento="recusada", motivo="GEDIV_PORTA_URL ausente"); return 1
        col = S / "coleta"
        reg.rodar("descobrir", [PY, "-m", "observatorio.coleta", "descobrir", "--dados", str(col), "--inicio", "2026-01-01",
                                "--fim", "2026-01-31", "--fonte", "auniao"], P / "descobrir.json")
        reg.rodar("piloto", [PY, "-m", "observatorio.coleta", "piloto", "--dados", str(col), "--fonte", "auniao"],
                  P / "piloto.json", aceita=(0, 3))
        reg.rodar("lotes", [PY, "-m", "observatorio.coleta", "lote", "--dados", str(col), "--mes", "2026-01", "--fonte",
                            "auniao", "--tamanho", "10", "--lotes", "3", "--pausa", "4", "--pausa-entre-lotes", "15"],
                  P / "lotes.json", aceita=(0, 3))
        reg.rodar("inventario", [PY, "-m", "observatorio.coleta", "inventario", "--dados", str(col), "--inicio",
                                 "2026-01-01", "--fim", "2026-01-31", "--fonte", "auniao"], P / "inventario.json", aceita=(0, 3))
        cad = preparar_online(reg, col, leitura)
    else:
        if not a.acervo:
            reg.escrever(etapa="preparar", evento="recusada", motivo="--acervo ausente"); return 1
        cad = preparar_offline(Path(a.acervo), leitura)

    for c in cad:
        c["integro"], c["paginas"] = integro(leitura / c["arquivo"])
    reg.escrever(etapa="preparar", evento="fim", cadernos=len(cad), integros=sum(bool(c["integro"]) for c in cad),
                 paginas=sum(c["paginas"] or 0 for c in cad))
    if not cad or not all(c["integro"] for c in cad):
        reg.escrever(etapa="preparar", evento="falha",
                     motivo="nenhum PDF" if not cad else "PDF sem integridade",
                     cadernos_com_problema=[c["sha256"][:16] for c in cad if not c["integro"]])
        _fechar(reg, S, cad, dados, None); return 1

    # 2. leitura, caderno a caderno (registro antes e depois de cada um)
    for c in cad:
        cmd = [PY, "scripts/rodada_teste/ler_uma.py", str(leitura / c["arquivo"]), str(dados), "--url", c["url"]]
        if c["data"]:
            cmd += ["--data", c["data"]]
        r = reg.rodar("leitura", cmd, ident=c["sha256"][:16], aceita=(0,))
        with (P / "leitura.jsonl").open("a", encoding="utf-8") as f:
            f.write((r.stdout.strip() or json.dumps({"arquivo": c["arquivo"], "sem_saida": True})) + "\n")
    lidos = sqlite3.connect(dados / "observatorio.sqlite3").execute(
        "SELECT COUNT(DISTINCT sha256) FROM leitura WHERE situacao <> 'ERRO'").fetchone()[0] \
        if (dados / "observatorio.sqlite3").exists() else 0
    reg.escrever(etapa="verificar_leitura", evento="fim", cadernos=len(cad), lidos=lidos)
    if lidos != len(cad) or reg.falhas:
        reg.escrever(etapa="verificar_leitura", evento="falha",
                     motivo=f"{len(cad) - lidos} caderno(s) sem leitura; a rodada para antes da conciliação")
        _fechar(reg, S, cad, dados, None); return 1
    if a.so_leitura:
        _fechar(reg, S, cad, dados, None); return 0

    # 3. etapas seguintes
    d = str(dados)
    reg.rodar("republicacao_pares", [PY, "-m", "observatorio.gerencias.gediv.republicacao_pares", "--dados", d],
              P / "republicacao-pares.json")
    reg.rodar("releitura_celula", [PY, "-m", "observatorio.leitura.releitura_celula", "--dados", d, "--acervo",
                                   str(leitura), "--cache", str(S / "cache-releitura.json")], P / "releitura-celula.json")
    reg.rodar("outras_licencas", [PY, "-m", "observatorio.gerencias.gediv.outras_licencas", "--dados", d,
                                  "--acervo", str(leitura)],
              P / "outras-licencas.json")
    reg.rodar("conferir_leituras", [PY, "-m", "observatorio.operacao", "conferir-leituras", "--dados", d],
              P / "conferir-leituras.json", aceita=(0, 3))
    reg.rodar("mestre", [PY, "-m", "observatorio.operacao.mestre", "--dados", d, "--saida", str(S / "excel-csv")],
              P / "paridade.json")
    reg.rodar("painel_csv", [PY, "scripts/rodada_teste/painel_da_base.py", d, str(S / "painel")], P / "painel.json")
    reg.rodar("sanitizar", [PY, "scripts/rodada_teste/sanitizar.py", str(S / "excel-csv"), str(S / "csv-sanitizado")],
              P / "sanitizar.json")
    # 4. placar por edição e lacunas para a conferência pela foto (sem nomes): mesma base e mesmo painel.csv
    reg.rodar("fila", [PY, "scripts/rodada_teste/fila_divergencias.py", str(dados / "observatorio.sqlite3"),
                       str(S / "conferencia" / "fila-por-causa.csv")], P / "fila.json")
    extra = (["--oficial", a.oficial] if a.oficial else []) + (["--matriz", a.matriz] if a.matriz else [])
    reg.rodar("placar", [PY, "scripts/rodada_teste/placar_lacunas.py", d, str(leitura), str(S / "painel" / "painel.csv"),
                         str(S / "conferencia" / "fila-por-causa.csv"), str(S / "conferencia"), *extra], P / "placar.json")
    # 4b. todos os bloqueios de cada linha retida e o que cada leitor viu (privado + versão sem nomes)
    reg.rodar("diagnostico_retidas", [PY, "scripts/rodada_teste/diagnostico_retidas.py", d, str(leitura),
                                      str(S / "conferencia")], P / "diagnostico-retidas.json")
    # 5. conferência contra a auditoria independente (contagem por ato e Outras Licenças por edição; não corrige nada)
    ref = Path(a.referencia)
    ref_g, ref_o = ref / "referencia-auditoria-gediv.json", ref / "referencia-auditoria-outras-licencas.json"
    if ref_g.exists() and ref_o.exists():
        reg.rodar("auditoria", [PY, "scripts/rodada_teste/conferir_auditoria.py", d, str(ref_g), str(ref_o),
                                str(S / "conferencia")], P / "conferencia-auditoria.json")
    else:                                             # sem referência: fica registrado, não some em silêncio
        reg.escrever(etapa="auditoria", evento="sem_referencia", pasta=str(ref))
    _fechar(reg, S, cad, dados, S / "painel" / "painel.csv")
    return 1 if reg.falhas else 0


def _commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=RAIZ, capture_output=True, text=True).stdout.strip() or None
    except Exception:  # noqa: BLE001
        return None


def _fechar(reg: Registro, S: Path, cad, dados: Path, painel: Path | None):
    try:
        est = estados_finais(cad, dados, painel) if (dados / "observatorio.sqlite3").exists() else \
            [{"caderno_id": c["sha256"][:16], "arquivo": c["arquivo"], "integro": c.get("integro"), "lido": None} for c in cad]
    except Exception as e:  # noqa: BLE001
        est = [{"erro": sanitizar(repr(e))}]
    (S / "provas" / "estado-cadernos.json").write_text(json.dumps(est, ensure_ascii=False, indent=1), encoding="utf-8")
    reg.escrever(etapa="rodada", evento="fim", falhas=reg.falhas, cadernos=len(cad),
                 lidos=sum(1 for e in est if e.get("lido")), conciliados=sum(1 for e in est if e.get("conciliado")),
                 publicados_em_teste=sum(1 for e in est if e.get("publicado_em_teste")))


def _com_registro(argv=None) -> int:
    """Qualquer exceção inesperada vira registro sanitizado e código 1, nunca silêncio."""
    try:
        return principal(argv)
    except Exception as e:  # noqa: BLE001
        saida = next((argv or sys.argv[1:])[i + 1] for i, x in enumerate(argv or sys.argv[1:]) if x == "--saida")
        Registro(Path(saida) / "provas").escrever(etapa="rodada", evento="excecao", erro=sanitizar(f"{type(e).__name__}: {e}"))
        return 1


if __name__ == "__main__":
    sys.exit(_com_registro())
