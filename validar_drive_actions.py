import hashlib, contextlib, importlib.util, io, json, re, sqlite3, sys, tarfile, tempfile, types, urllib.parse
from pathlib import Path
from unittest.mock import patch

RUN = "gha-gediv-20261204-c7a1"
NAMES = ("painel-observatorio.csv", "preliminar.json", "situacao-leituras.csv")
BASE = "base-ensaio.tar.gz"
PINS = {'painel-observatorio.csv': '2e65b785351ac3b1b0ac16d03cb22719e63b4ab6a3adfa1ab5fcbf6655b16e7e', 'preliminar.json': '2453bf4aabfd3a6038fcbf39b826bb752131841c6a36b67f857a44dce3695f71', 'situacao-leituras.csv': '552e020c133cc5a3245de018f001e8cdf2cb41c6fff0d3ca9820085a6c60a27d', 'base-ensaio.tar.gz': '6104f189eed44d3bc59a642bd4cc1edb665a9d3db52f9f40c65f6d93a3c46b12'}
PARENT_PIN = '86ca931a0f3ce6c8031c09fa9382d9f8579798b9bf9abf0a86920116125470db'
QUEUE = "reenvio-espelho-painel.json"
VALID_ID = re.compile(r"[A-Za-z0-9_-]{10,120}\Z")
HERE = Path(__file__).resolve().parent
def load(name, file):
    s = importlib.util.spec_from_file_location(name, HERE/file)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m
class FalhaDeIsolamento(RuntimeError):
    """Código público fixo. Nunca registra nome de arquivo vindo da API, ID ou credencial."""
    pass
def only(xs, escopo):
    if len(xs)!=1:
        raise FalhaDeIsolamento(f"{escopo}_{'NAO_ENCONTRADO' if not xs else 'AMBIGUO'}")
    return xs[0]
def seed(n):
    return (RUN + ":somente-ficticio:" + n + "\n").encode()
def write_data(path, batch):
    path.mkdir()
    for n in NAMES:
        (path/n).write_bytes((RUN+":"+batch+":"+n+"\n").encode())
def validate():
    S=load("estado_ref","estado_ref.py")
    pedir=S._pedir
    def query(q, fields):
        params=urllib.parse.urlencode({"q":q,"fields":"nextPageToken,files("+fields+")","pageSize":100,
                     "supportsAllDrives":"true","includeItemsFromAllDrives":"true"})
        with pedir(S.API+"?"+params,tempo=25) as r: res=json.load(r)
        if res.get("nextPageToken"): raise FalhaDeIsolamento("RESULTADO_DE_CONSULTA_NAO_EXCLUSIVO")
        return res.get("files",[])
    def clean_id(id):
        if not VALID_ID.fullmatch(id): raise RuntimeError("identificador inválido")
        return id
    def get(id):
        with pedir(f"{S.API}/{clean_id(id)}?alt=media&supportsAllDrives=true",tempo=25) as r: return r.read(1048577)
    ids={}
    for n in (*NAMES,BASE):
        row=only(query(f"trashed = false and name = '{RUN}-{n}'","id,name,parents,capabilities(canEdit)"), "ARQUIVO_TESTE")
        id=clean_id(row["id"])
        if hashlib.sha256(id.encode("ascii")).hexdigest()!=PINS[n]:
            raise FalhaDeIsolamento("ARQUIVO_TESTE_ID_INESPERADO")
        parents=row.get("parents") or []
        if parents and (len(parents)!=1 or hashlib.sha256(clean_id(parents[0]).encode("ascii")).hexdigest()!=PARENT_PIN):
            raise FalhaDeIsolamento("PASTA_PAI_INESPERADA")
        if not row.get("capabilities",{}).get("canEdit"):
            raise FalhaDeIsolamento("SEM_EDICAO_NO_ARQUIVO_TESTE")
        if get(id)!=seed(n):
            raise FalhaDeIsolamento("CONTEUDO_INICIAL_DIVERGENTE")
        ids[n]=id
    assert len(set(ids.values()))==4
    print("Quatro arquivos de teste exclusivos conferidos; a publicação continua desligada.")
    def put(n, payload, mime):
        id=ids[n]
        if len(payload)>1048576: raise RuntimeError("carga de teste acima do limite")
        with pedir(f"{S.UPLOAD}/{id}?uploadType=media&supportsAllDrives=true",metodo="PATCH",dados=payload,
                   cabecalhos={"Content-Type":mime},tempo=25) as r: r.read()
        if get(id)!=payload: raise RuntimeError("confirmação de conteúdo não coincide")
    estado=types.SimpleNamespace(ErroEstado=S.ErroEstado,API="https://drive.invalid/files",UPLOAD="https://drive.invalid/upload")
    rodada=1; enviados=[]
    def adapter(url,*,metodo="GET",dados=None,cabecalhos=None,**kwargs):
        u=urllib.parse.urlsplit(url)
        if u.hostname!="drive.invalid": raise RuntimeError("adaptador fora do teste")
        if metodo=="GET":
            n=urllib.parse.parse_qs(u.query)["q"][0].split("'")[1]
            return io.BytesIO(json.dumps({"files":[{"id":ids[n]}]}).encode())
        assert metodo=="PATCH"
        n=next(n for n in NAMES if u.path.endswith("/"+ids[n]))
        if rodada==1 and n==NAMES[0]: raise S.ErroEstado("falha injetada exclusivamente no primeiro teste")
        put(n,dados,cabecalhos["Content-Type"])
        enviados.append(n)
        return io.BytesIO(b"OK")
    estado._pedir=adapter
    with patch.dict(sys.modules,{"estado":estado,**{n:types.ModuleType(n) for n in ("migracao","reparo","releitura")}}):
        m=load("candidato","nuvem.py")
    assert m.PUBLICAR_PAINEL=="0"
    with tempfile.TemporaryDirectory() as root:
        p=Path(root); dados=p/"base1"; dados.mkdir(); painel=p/"painel1"; write_data(painel,"lote-1")
        with contextlib.closing(sqlite3.connect(dados/S.BANCO)) as b,b:
            b.execute("CREATE TABLE teste (etapa INTEGER)")
            b.execute("INSERT INTO teste VALUES (1)")
        r=m._envio_independente(dados,painel)
        assert r["pendentes"]==[NAMES[0]] and enviados==list(NAMES[1:]) and get(ids[NAMES[0]])==seed(NAMES[0])
        a=p/"base1.tar.gz"; S.empacotar(dados,a); put(BASE,a.read_bytes(),"application/gzip")
        anterior={n:get(ids[n]) for n in NAMES[1:]}
        print("Etapa 1: dois arquivos enviados, base salva e primeiro arquivo em fila.")
        rodada=2; enviados.clear(); base2=p/"base2";base2.mkdir()
        with tarfile.open(fileobj=io.BytesIO(get(ids[BASE])),mode="r:gz") as tf: tf.extractall(base2,filter="data")
        painel2=p/"painel2";write_data(painel2,"lote-2-ignorar-na-retomada")
        s=m._envio_independente(base2,painel2)
        assert s["completo"] and enviados==[NAMES[0]] and not (base2/QUEUE).exists()
        assert get(ids[NAMES[0]])==(painel/NAMES[0]).read_bytes()
        assert all(get(ids[n])==v for n,v in anterior.items())
        with contextlib.closing(sqlite3.connect(base2/S.BANCO)) as b,b:
            b.execute("INSERT INTO teste VALUES (2)")
        a=p/"base2.tar.gz";S.empacotar(base2,a);put(BASE,a.read_bytes(),"application/gzip")
        final=p/"final";final.mkdir()
        with tarfile.open(fileobj=io.BytesIO(get(ids[BASE])),mode="r:gz") as tf: tf.extractall(final,filter="data")
        with contextlib.closing(sqlite3.connect(final/S.BANCO)) as b:
            assert b.execute("PRAGMA integrity_check").fetchone()==("ok",)
            assert b.execute("SELECT etapa FROM teste ORDER BY etapa").fetchall()==[(1,),(2,)]
        assert not (final/QUEUE).exists()
        print("Etapa 2: só o arquivo faltante foi reenviado; base íntegra e sem fila.")
if __name__ == "__main__":
    try: validate()
    except FalhaDeIsolamento as e:
        print(f"Preparação do Drive recusada: {e}. Nenhum envio autorizado.",file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print("Ensaio encerrado sem confirmar a integração com o Drive ("+type(e).__name__+").",file=sys.stderr)
        sys.exit(1)
