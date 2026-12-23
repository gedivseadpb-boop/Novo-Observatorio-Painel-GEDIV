"""Cópia SANITIZADA dos CSVs do Excel mestre para o pacote compartilhável: sem nome, matrícula, processo, cargo,
lotação, texto ou detalhe livre. Processo e matrícula viram códigos de conferência (SHA-256, 12 caracteres), que a
Dot recalcula a partir do PDF oficial para casar linha a linha. Uso: sanitizar.py <pasta excel-csv> <saida>"""
import csv, hashlib, io, json, re, sys
from pathlib import Path
REMOVER = {"servidor", "matricula", "processo", "cargo", "lotacao", "texto", "detalhe", "titulo", "processos_citados", "trecho"}
CODIGO = {"processo", "matricula"}
MASCARA = re.compile(r"[A-Z]{2,5}-[A-Z]{2,4}-?\d{4}/?\d{3,6}|\b\d{2,3}\.\d{3}-\d\b|\b\d{5,7}-\d\b")
m = lambda v: MASCARA.sub("<mascarado>", v)
h = lambda v: hashlib.sha256(str(v).strip().encode()).hexdigest()[:12] if str(v).strip() else ""
ent, sai = Path(sys.argv[1]), Path(sys.argv[2]); sai.mkdir(parents=True, exist_ok=True)
man = {}
for f in sorted(ent.glob("*.csv")):
    linhas = list(csv.DictReader(io.StringIO(f.read_text(encoding="utf-8")), delimiter=";"))
    if not linhas:
        (sai / f.name).write_text("", encoding="utf-8"); continue
    cols = [c for c in linhas[0] if c not in REMOVER] + [f"codigo_{c}" for c in linhas[0] if c in CODIGO]
    buf = io.StringIO(); w = csv.writer(buf, delimiter=";", lineterminator="\n"); w.writerow(cols)
    for l in linhas:
        w.writerow([m(l[c]) if not c.startswith("codigo_") else h(l[c[7:]]) for c in cols])
    (sai / f.name).write_text(buf.getvalue(), encoding="utf-8")
    man[f.name] = {"linhas": len(linhas), "colunas": cols, "sha256": hashlib.sha256(buf.getvalue().encode()).hexdigest()}
(sai / "manifesto-sanitizado.json").write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({k: v["linhas"] for k, v in man.items()}))
