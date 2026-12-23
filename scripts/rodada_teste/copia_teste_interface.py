"""Cópia de TESTE do painel (autorizada em 20/12/2026): acrescenta, sem mexer em cabeçalho, cores nem login,
(1) download pelos menus já existentes (Excel/CSV/PNG) usando o recurso de downloads do visualizador privado,
(2) imagem fiel do ato na janela de detalhe e na lateral (recorte LIMPO da página do Diário, sem grifo; legenda com
    resenha, processo ou Nº do documento e link para a página original) e
(3) cartão separado de Outras licenças (fora dos 2 eixos; não entra nos totais).
Uso: copia_teste_interface.py <index.html da réplica> <pasta recortes> <outras_licencas.csv> <saída>"""
import csv, json, shutil, sys
from collections import Counter
from pathlib import Path

src, rec, outras, out = map(Path, sys.argv[1:5])
out.mkdir(parents=True, exist_ok=True)
html = src.read_text(encoding="utf-8")
ancora = "const dlg=$('#docModal');if(!dlg.open)dlg.showModal();"
assert html.count(ancora) == 1, "âncora da janela de detalhe não encontrada"
html = html.replace(ancora, "try{window.__gedivRecorte&&window.__gedivRecorte(r);}catch(e){}" + ancora)
ancora2 = "$('#reviewSelectionBtn')?.addEventListener('click',()=>openReviewModal('decisao',[r]));\n };"
assert html.count(ancora2) == 1, "âncora da lateral não encontrada"
html = html.replace(ancora2, ancora2[:-3] + "\n  try{window.__gedivRecorteLateral&&window.__gedivRecorteLateral(r);}catch(e){}\n };")

man = json.loads((rec / "recortes.json").read_text())
(out / "recortes").mkdir(exist_ok=True)
for k, v in man.items():
    if v["arquivo"]:
        shutil.copy2(rec / v["arquivo"], out / "recortes" / v["arquivo"])
mapa = {k: {"p": v["pagina"], "ok": bool(v["arquivo"]), "r": v.get("resenha", ""), "rt": v.get("referencia_tipo", ""),
            "rv": v.get("referencia", ""), "u": v.get("link", "")} for k, v in man.items()}

linhas = list(csv.DictReader(open(outras, encoding="utf-8-sig"), delimiter=";"))
ol = [{"d": l["data_publicacao"], "r": l["resenha"], "p": l["pagina"], "t": l["subtipo"].capitalize(),
       "g": l["regime"].capitalize(), "n": l["dias"], "i": l["inicio"], "f": l["termino"]} for l in linhas]
cont = Counter(l["subtipo"] for l in linhas)

js = r"""
<style id="gediv-teste-extra">
.gediv-recorte{margin-top:16px;border-top:1px solid #d9e3ee;padding-top:12px}
.gediv-recorte h3{font-size:13px;margin:0 0 8px;color:#1c3e60}
.gediv-recorte .moldura{overflow:auto;max-height:420px;border:1px solid #d9e3ee;border-radius:6px;background:#fff}
.gediv-recorte img{display:block;max-width:100%;height:auto}
.gediv-recorte p{font-size:11px;color:#5b6b7c;margin:6px 0 0}
.gediv-ol{background:#fff;border:1px solid #d9e3ee;border-radius:8px;padding:12px 14px;margin:12px 0}
.gediv-ol h3{font-size:14px;margin:0 0 4px;color:#1c3e60}
.gediv-ol .sub{font-size:11px;color:#5b6b7c;margin:0 0 10px}
.gediv-ol .nums{display:flex;gap:18px;flex-wrap:wrap;margin-bottom:8px}
.gediv-ol .nums div{font-size:12px;color:#1c3e60}.gediv-ol .nums b{font-size:20px;display:block;color:#1265ef}
.gediv-ol details summary{cursor:pointer;font-size:12px;color:#1265ef}
.gediv-ol table{width:100%;border-collapse:collapse;font-size:11px;margin-top:8px}
.gediv-ol th,.gediv-ol td{border-bottom:1px solid #eef2f7;padding:4px 6px;text-align:left}
.gediv-aviso{position:fixed;left:50%;bottom:18px;transform:translateX(-50%);background:#1c3e60;color:#fff;padding:9px 14px;border-radius:6px;font-size:12px;z-index:99999}
</style>
<script id="gediv-teste-extra-js">
(function(){
  const RECORTES=__MAPA__, OUTRAS=__OUTRAS__, CONT=__CONT__;
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function aviso(t){const d=document.createElement('div');d.className='gediv-aviso';d.textContent=t;document.body.appendChild(d);setTimeout(()=>d.remove(),4200);}
  // (1) Downloads: os menus existentes geram um link "download"; aqui ele passa pelo recurso do visualizador.
  let dl=null;
  const pronto=(window.claude&&typeof window.claude.use==='function')?Promise.resolve(window.claude.use('downloads')).then(d=>{dl=d;return d;}).catch(()=>null):Promise.resolve(null);
  const cliqueOriginal=HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click=function(){
    const nome=this.getAttribute('download'),href=this.href||'';
    if(nome&&href.startsWith('blob:')){
      const a=this;
      fetch(href).then(r=>r.blob()).then(async b=>{
        await pronto;
        if(!dl){return cliqueOriginal.call(a);}
        try{await dl.save({filename:nome,data:b});}
        catch(e){const c=e&&e.code;if(c==='declined')return;
          aviso(c==='rate_limited'?'Já há um download aguardando confirmação.':'Não foi possível baixar aqui ('+(c||'erro')+'). Abra o painel no navegador do computador.');}
      }).catch(()=>aviso('Não foi possível preparar o arquivo.'));
      return;
    }
    return cliqueOriginal.call(this);
  };
  // (2) Imagem do ato na janela de detalhe e na lateral: recorte limpo + identificação + link da página original
  function legenda(m){
    const id=[m.r?'Resenha '+esc(m.r):'',m.rv?esc(m.rt)+' '+esc(m.rv):''].filter(Boolean).join(' · ');
    const link=m.u?' <a class="gediv-original" href="'+esc(m.u)+'" target="_blank" rel="noopener">Abrir a página original (p. '+esc(m.p)+')</a>':'';
    return '<p>'+(id?id+'. ':'')+'Imagem da própria página publicada, sem marcação.'+link+'</p>';
  }
  window.__gedivRecorte=function(r){
    const body=document.getElementById('docModalBody');if(!body||!r)return;
    body.querySelector('.gediv-recorte')?.remove();
    const m=RECORTES[r.id],sec=document.createElement('section');sec.className='gediv-recorte';
    if(m&&m.ok){
      sec.innerHTML='<h3>Como o ato saiu no Diário Oficial (página '+esc(m.p)+')</h3><div class="moldura"><img alt="Recorte da página '+esc(m.p)+' do Diário Oficial com o ato deste registro" src="recortes/'+esc(r.id)+'.jpg"></div>'+legenda(m);
    }else{
      sec.innerHTML='<h3>Como o ato saiu no Diário Oficial</h3><p>Recorte indisponível: a linha deste processo não foi localizada na página. Use o link do Diário acima.</p>';
    }
    body.appendChild(sec);
  };
  window.__gedivRecorteLateral=function(r){
    const card=document.getElementById('selectedProcCard');if(!card||!r)return;
    card.querySelector('.gediv-recorte')?.remove();
    const m=RECORTES[r.id],sec=document.createElement('section');sec.className='gediv-recorte';
    sec.innerHTML=(m&&m.ok)
      ?'<h3>Como o ato saiu no Diário (pág. '+esc(m.p)+')</h3><div class="moldura"><img alt="Recorte da página '+esc(m.p)+' do Diário Oficial com o ato deste registro" src="recortes/'+esc(r.id)+'.jpg"></div>'+legenda(m)
      :'<h3>Como o ato saiu no Diário</h3><p>Recorte indisponível: a linha deste processo não foi localizada na página. Use “Abrir página no DOE”.</p>';
    const ref=card.querySelector('.sel-hist-wrap');ref?card.insertBefore(sec,ref):card.appendChild(sec);
    sec.querySelector('img')?.addEventListener('click',()=>{document.getElementById('openDocEvidenceBtn')?.click();});
  };
  // (3) Cartão separado de Outras licenças (fora dos 2 eixos)
  function cartao(){
    if(document.querySelector('.gediv-ol'))return;
    const alvo=document.getElementById('kpis');if(!alvo)return;
    const c=document.createElement('section');c.className='gediv-ol';c.setAttribute('aria-label','Outras licenças');
    const linhas=OUTRAS.map(o=>'<tr><td>'+esc(o.d.split('-').reverse().join('/'))+'</td><td>'+esc(o.r)+'</td><td>'+esc(o.p)+'</td><td>'+esc(o.t)+'</td><td>'+esc(o.g)+'</td><td>'+esc(o.n)+'</td><td>'+esc(o.i)+' a '+esc(o.f)+'</td></tr>').join('');
    c.innerHTML='<h3>Outras licenças publicadas pela GEDIV</h3><p class="sub">Separado dos 2 eixos do painel: não entra nos totais nem nos gráficos.</p>'
      +'<div class="nums"><div><b>'+OUTRAS.length+'</b>no total</div><div><b>'+(CONT.MATERNIDADE||0)+'</b>maternidade</div><div><b>'+(CONT.PATERNIDADE||0)+'</b>paternidade</div></div>'
      +'<details><summary>Ver a lista ('+OUTRAS.length+')</summary><table><thead><tr><th>Data</th><th>Resenha</th><th>Pág.</th><th>Tipo</th><th>Vínculo</th><th>Dias</th><th>Período</th></tr></thead><tbody>'+linhas+'</tbody></table></details>';
    alvo.insertAdjacentElement('afterend',c);
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',cartao);else cartao();
  new MutationObserver(()=>cartao()).observe(document.documentElement,{childList:true,subtree:true});
})();
</script>
"""
js = (js.replace("__MAPA__", json.dumps(mapa).replace("<", "\\u003c"))
        .replace("__OUTRAS__", json.dumps(ol, ensure_ascii=False).replace("<", "\\u003c"))
        .replace("__CONT__", json.dumps(cont)))
assert html.count("</body>") == 1
html = html.replace("</body>", js + "</body>")
(out / "index.html").write_text(html, encoding="utf-8")
print(json.dumps({"recortes": sum(v["ok"] for v in mapa.values()), "sem_recorte": [k for k, v in mapa.items() if not v["ok"]],
                  "outras_licencas": len(ol), "por_tipo": cont}, ensure_ascii=False))
