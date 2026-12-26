"""Prova de ponta a ponta com UM Diário, numa base nova e descartável (só para teste, 26/12/2026).

    python scripts/rodada_teste/um_diario.py --dia 2026-12-15 --saida PASTA              baixa pela porta (GEDIV_PORTA_URL) e lê
    python scripts/rodada_teste/um_diario.py --dia 2026-12-15 --saida PASTA --pdf ARQ    lê um PDF já baixado, sem rede

Usa a coleta e a rotina de todo dia, sem mudar nada delas. Não conhece a base oficial, o Drive, a planilha do painel nem o painel:
as chaves desses serviços são retiradas do ambiente antes de começar. O registro mostra só contagens, códigos e uma impressão
digital do resultado; nome, matrícula e processo nunca saem na tela. Sai com código 1 se o Diário não vier ou não for lido inteiro."""
from __future__ import annotations

import argparse, contextlib, hashlib, json, os, re, sqlite3, sys, time
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
CHAVES = ("GOOGLE_TOKEN", "GEDIV_ESTADO_NOME", "GEDIV_ESTADO_ID", "CLOUDFLARE_API_TOKEN", "GEDIV_BACKUP_CHAVE", "GEDIV_BACKUP_CHAVE_ARQUIVO",
          "GEDIV_IA_LOCAL", "GEDIV_IA_LOCAL_2", "GEDIV_IA_COMANDO", "GEDIV_PAINEL_DRIVE_DIR")
CAMPOS = ("a.tipo a.numero a.sufixo a.pagina a.data_expediente a.natureza a.eixo a.modalidade a.grupo a.subcategoria d.pagina d.processo "
          "d.servidor d.matricula d.lotacao d.cargo d.detalhe d.resultado d.validacao").split()


def resumo(base: Path, dia: date) -> dict:
    con = sqlite3.connect(f"file:{base.as_posix()}?mode=ro", uri=True)
    try:
        pubs = con.execute("SELECT estado, sha256 FROM publicacao WHERE data_publicacao = ? ORDER BY ordem", (dia.isoformat(),)).fetchall()
        outros = con.execute("SELECT count(*), count(sha256) FROM publicacao WHERE data_publicacao <> ?", (dia.isoformat(),)).fetchone()
        linhas = con.execute(f"SELECT {', '.join(CAMPOS)} FROM decisao d JOIN ato a ON a.id=d.ato_id WHERE d.vigente=1 AND a.gerencia='GEDIV'").fetchall()
        natureza, valid = CAMPOS.index("a.natureza"), CAMPOS.index("d.validacao")
        marcas = {c: hashlib.sha256(json.dumps(sorted(str(l[i]) for l in linhas), ensure_ascii=False).encode()).hexdigest()[:12] for i, c in enumerate(CAMPOS)}
        return {"diarios": [[e, (s or "")[:16]] for e, s in pubs], "outros_dias_na_lista_do_site": outros[0], "outros_dias_baixados": outros[1], "decisoes": len(linhas), "originais": sum(l[natureza] == "ORIGINAL" for l in linhas),
                "situacao": {str(v): sum(l[valid] == v for l in linhas) for v in sorted({l[valid] for l in linhas}, key=str)},
                "resenhas": len({l[1] for l in linhas}), "licencas": con.execute("SELECT count(*) FROM outra_licenca").fetchone()[0],
                "digital": hashlib.sha256(json.dumps(sorted(map(str, linhas)), ensure_ascii=False).encode()).hexdigest()[:32], "campos": marcas}
    finally:
        con.close()


def main() -> int:
    p = argparse.ArgumentParser(); p.add_argument("--dia", type=date.fromisoformat, required=True); p.add_argument("--saida", type=Path, required=True)
    p.add_argument("--pdf", type=Path); a = p.parse_args()
    for k in CHAVES:
        os.environ.pop(k, None)
    os.environ.update(GEDIV_PUBLICAR_PAINEL="0", GEDIV_SEM_ACERVO="1")   # como na nuvem: o PDF é apagado depois de lido
    dados = a.saida / "dados"; dados.mkdir(parents=True)  # pasta que já existe é recusada: a base é sempre nova
    from observatorio.coleta import coletor
    from observatorio.nucleo.acervo import Acervo
    from observatorio.nucleo.banco import Banco
    from observatorio.operacao import rotina
    real, tempo = rotina._cli, {}

    def cli(args):
        t = time.time()
        try:
            if args[0] == "coletar-intervalo":
                if "--reverificar" in args:
                    return 0
                if a.pdf:
                    b, ac = Banco(dados / "observatorio.sqlite3"), Acervo(dados / "acervo")
                    try:
                        return 0 if coletor.importar_manual(b, ac, a.pdf.read_bytes(), a.dia, f"manual:{a.pdf.name}", a.pdf.name)["aceito"] else 1
                    finally:
                        b.fechar()
                # Só o dia pedido, em vez da janela de vários dias.
                return real(["coletar-intervalo", "--fonte", "auniao", "--inicio", a.dia.isoformat(), "--fim", a.dia.isoformat(), "--limite", "5", "--dados", str(dados)])
            return real(args)
        finally:
            tempo[args[0]] = round(tempo.get(args[0], 0) + time.time() - t)

    rotina._cli = cli
    t = time.time()
    with open(a.saida / "registro.txt", "w", encoding="utf-8") as f, contextlib.redirect_stdout(f):
        r = rotina.executar(dados, hoje=a.dia)
    s = resumo(dados / "observatorio.sqlite3", a.dia)
    print("TEMPO", round(time.time() - t), "s", json.dumps({k: v for k, v in tempo.items() if v >= 2}))
    print("ETAPAS COM AVISO", json.dumps({e["etapa"]: e["codigo"] for e in r["etapas"] if e["codigo"] not in (0, None)}))
    copia = Path(os.environ.get("GEDIV_COPIA_PDF_DIR") or "-")
    print("PDF", json.dumps({"na_copia_de_30_dias": len(list(copia.glob("*.pdf"))) if copia.is_dir() else 0, "que_sobrou_na_base": len(list((dados / "acervo").rglob("*.pdf")))}))
    print("RESULTADO", json.dumps(s, ensure_ascii=False))
    if not s["diarios"]:
        print("O Diário deste dia não veio."); return 1
    return 0 if all(re.fullmatch("[0-9a-f]{16}", h) for _, h in s["diarios"]) and s["decisoes"] and not s["outros_dias_baixados"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
