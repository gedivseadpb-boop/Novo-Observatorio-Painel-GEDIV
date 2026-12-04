import contextlib, hashlib, importlib.util, io, json, os, socket, sqlite3, sys, tarfile, tempfile, types
import urllib.parse, urllib.request
from pathlib import Path
from unittest.mock import patch

D = Path(__file__).resolve().parent
NOMES = ("painel-observatorio.csv","preliminar.json","situacao-leituras.csv")
FILA = "reenvio-espelho-painel.json"

def carregar(nome, path, git_blob=None):
    if git_blob:
        raw=path.read_bytes()
        assert hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()==git_blob
    spec=importlib.util.spec_from_file_location(nome,path)
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

def bloqueada(*a,**k):
    raise AssertionError("rede não autorizada")

class ErroMigracao(RuntimeError): pass

def executar(path, periodo, anterior=None, falha=None, tipo="http", sem_artefato=None, falha_base=False, nativo=False, rc_leitura=0):
    tentativas, transferidos, efeitos, controles = [], {}, [], []
    arquivo_base=None
    estado=carregar("estado",D/"estado_ref.py","35d2e7a9a601aa509e3bd16556e2ba79d5177e73")
    # Modelo Drive fechado. O empacotamento local da base é o original verificado acima.
    ids={x:f'f{i}' for i,x in enumerate(NOMES)}
    def erro():
        raise (TimeoutError("timeout simulado") if tipo=="timeout" else estado.ErroEstado("HTTP 503 simulado"))
    def pedido(url, *, metodo="GET", tempo=300, **kwargs):
        p=urllib.parse.urlsplit(url)
        assert p.hostname=="drive.invalid" and tempo<=60
        if metodo=="GET":
            nome=urllib.parse.parse_qs(p.query)["q"][0].split("'")[1]
            if falha==nome and tipo=="consulta": erro()
            return io.BytesIO(json.dumps({"files":[] if falha==nome and tipo=="ausente" else [{"id":ids[nome]}]}).encode())
        assert metodo=="PATCH"
        nome=next(n for n,v in ids.items() if p.path.endswith("/"+v))
        tentativas.append(nome)
        if falha==nome: erro()
        transferidos[nome]=kwargs["dados"].decode()
        return io.BytesIO(b"OK")
    def baixar(dados):
        dados.mkdir()
        if anterior:
            with tarfile.open(fileobj=io.BytesIO(anterior),mode="r:gz") as t: t.extractall(dados,filter="data")
        else:
            with contextlib.closing(sqlite3.connect(dados/estado.BANCO)) as c,c:
                c.execute("CREATE TABLE inventario (periodo TEXT PRIMARY KEY)")
        return "versao-simulada"
    def subir(dados,versao):
        nonlocal arquivo_base
        efeitos.append("salvar")
        assert versao=="versao-simulada"
        if falha_base: raise estado.ErroEstado("falha de versão concorrente simulada")
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"estado.tar.gz"
            estado.empacotar(dados,p)
            arquivo_base=p.read_bytes()
        return "ok"
    for k,v in dict(API="https://drive.invalid/files",UPLOAD="https://drive.invalid/upload",_pedir=pedido,
                    localizar=lambda:{},e_reserva=lambda _:False,baixar=baixar,subir=subir).items(): setattr(estado,k,v)
    def cli(args):
        nome=args[0]
        dados=Path(args[args.index("--dados")+1])
        if nome=="executar":
            with contextlib.closing(sqlite3.connect(dados/estado.BANCO)) as c,c:
                c.execute("INSERT OR REPLACE INTO inventario VALUES (?)",(periodo,))
            return rc_leitura
        if nome=="exportar-painel":
            dir=Path(args[args.index("--saida")+1]);dir.mkdir(exist_ok=True)
            for n in NOMES:
                if n!=sem_artefato: (dir/n).write_text(f"{periodo}:{n}",encoding="utf-8")
        if nome=="enviar-nuvem":
            efeitos.append("publicou")
            raise AssertionError("publicação proibida")
        return 0
    saida=types.SimpleNamespace(FALHA=1,SUCESSO=0,CONCLUIDO_COM_PENDENCIAS=3,NAO_EXECUTADO=4,NOMES={0:"SUCESSO",3:"PENDENCIAS",1:"FALHA"})
    op=types.ModuleType("observatorio.operacao");op.saida=saida
    nuvem=types.ModuleType("observatorio.nuvem");nuvem.cloudflare=types.SimpleNamespace(configurado=lambda _:True)
    obs=types.ModuleType("observatorio");obs.operacao=op;obs.nuvem=nuvem
    mocks={"estado":estado,"migracao":types.SimpleNamespace(ErroMigracao=ErroMigracao,importar_para_drive=lambda:"simulada"),
           "reparo":types.SimpleNamespace(restaurar_lidas=lambda _:{"restauradas":0,"continuam_na_fila":0}),
           "releitura":types.SimpleNamespace(baixar_lote=lambda _:{"baixadas":0,"tentadas":0,"na_fila":0},encerrar_lidas=lambda _:0),
           "observatorio":obs,"observatorio.operacao":op,"observatorio.nuvem":nuvem}
    with patch.dict(sys.modules,mocks),patch.dict(os.environ,{"GEDIV_NUVEM_TESTE":str(int(nativo))},clear=True),patch.object(socket.socket,"connect",bloqueada),patch.object(socket,"create_connection",bloqueada),patch.object(urllib.request,"urlopen",bloqueada),contextlib.redirect_stdout(io.StringIO()):
        rotina=carregar("observatorio.operacao.rotina",D/"rotina_ref.py","d8fd5c8550e38e22f12be76b6deac4ced066d71d")
        rotina._cli=cli
        rotina.janela_por_cobertura=lambda pasta,fontes,hoje,**kwargs:hoje
        def conduzir(*args,**kw):
            r=rotina.executar(*args,**kw)
            controles.extend(e["situacao"] for e in r["etapas"] if e["etapa"]=="painel_na_nuvem")
            return r
        op.rotina=types.SimpleNamespace(executar=conduzir)
        m=carregar("alvo",path)
        for n in ("_conta_cloudflare","_fontes_do_gabarito","_correcoes_da_planilha","_subir_planilha_do_painel","_subir_relatorio_fora_do_painel","_resumo","_isolar_teste"):
            if hasattr(m,n): setattr(m,n,lambda *args,**kwargs:None)
        m._contagens=lambda _:{"edicoes":1,"decisoes_vigentes":2,"ultima_edicao":"ficticia"}
        rc=m._principal_com_aviso()
    pendentes=[]
    if arquivo_base:
        with tarfile.open(fileobj=io.BytesIO(arquivo_base),mode="r:gz") as t:
            assert estado.BANCO in t.getnames()
            if FILA in t.getnames(): pendentes=list(json.load(t.extractfile(FILA)))
    assert "publicou" not in efeitos and controles==["RETIDO"], (efeitos,controles)
    return {"tentativas":tentativas,"transferidos":transferidos,"base":bool(arquivo_base),"pendentes":pendentes,
            "codigo":rc,"painel":controles[0]},arquivo_base

def main():
    res={}
    for p in ("nuvem.py","nuvem_teste.py"):
        path=D/p
        casos={}
        def rodar(n, periodo, prev=None, **kwargs):
            r, archive=executar(path,periodo,anterior=prev,**kwargs)
            casos[n]=r
            return r,archive
        r,_=rodar("normal","original")
        assert r["base"] and r["codigo"]==0 and len(r["transferidos"])==3 and not r["pendentes"]
        r,arch=rodar("falha_primeiro","original",falha=NOMES[0])
        assert r["tentativas"]==list(NOMES) and r["base"] and r["codigo"]==1
        assert list(r["transferidos"])==list(NOMES[1:]) and r["pendentes"]==[NOMES[0]]
        r,arch2=rodar("timeout_no_reenvio","posterior",arch,falha=NOMES[0],tipo="timeout")
        assert r["tentativas"]==[NOMES[0]] and r["base"] and r["codigo"]==1 and r["pendentes"]==[NOMES[0]]
        r,final=rodar("recuperacao_so_faltante","nova_geracao",arch2)
        assert r["tentativas"]==[NOMES[0]] and r["base"] and r["codigo"]==0 and not r["pendentes"]
        assert r["transferidos"]=={NOMES[0]:f"original:{NOMES[0]}"}
        r,_=rodar("proximo_lote","fresh",final)
        assert all(x.startswith("fresh:") for x in r["transferidos"].values()) and len(r["tentativas"])==3 and not r["pendentes"]
        for tipo in ("http","consulta","ausente"):
            r,_=rodar("falha_segundo_"+tipo,"original",falha=NOMES[1],tipo=tipo)
            assert r["base"] and r["codigo"]==1 and r["pendentes"]==[NOMES[1]] and list(r["transferidos"])==[NOMES[0],NOMES[2]]
        r,_=rodar("lote_incompleto","original",sem_artefato=NOMES[2])
        assert r["base"] and r["codigo"]==1 and not r["tentativas"]
        r,_=rodar("base_indisponivel","original",falha=NOMES[0],falha_base=True)
        assert not r["base"] and r["codigo"]==1 and len(r["transferidos"])==2
        r,_=rodar("modo_nativo","original",nativo=True)
        assert r["base"] and r["codigo"]==0 and not r["tentativas"]
        r,_=rodar("leitura_pendente","original",rc_leitura=3)
        assert r["base"] and r["codigo"]==0 and len(r["transferidos"])==3
        res[p]=casos
    print(json.dumps(res,ensure_ascii=False,indent=2))
if __name__=="__main__": main()
