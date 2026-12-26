"""Camada "números certos" do painel unificado (22/12/2026): ERR-01, ERR-02 e ERR-05 do Documento Único do projeto.

Aplicada por `scripts/construir_painel_unificado.py` por último, sobre o HTML já montado. Não toca no cabeçalho
(`.topbar`) e não cria nenhuma cor: usa os selos que o painel já tem.

1. Sem efeito (decisão da responsável, 22/12/2026): a decisão cancelada por ato validado sai dos totais, gráficos e
   listas e aparece só no cartão "Sem efeito", com a data do cancelamento. Vale para a DECISÃO ligada ao ato
   (`decisoesVinculadas`), nunca para a resenha inteira: os demais servidores da mesma resenha continuam contando.
   O INDEFERIMENTO anulado continua no mês em que saiu e aparece também no cartão (DEC-66, 24/12/2026).
2. Classe na Progressão Vertical (regra dela, 03/12/2026): vale de qualquer classe para qualquer outra (A→C, C→B). A
   tela passa a usar a mesma regra de `indicadores.classificar_nivel_vertical`; só classe igual dos dois lados fica
   para conferência. Classe de destino lida com a anterior ilegível conta pelo destino (D-19), também como na base.
"""
from __future__ import annotations


def _troca(html: str, antigo: str, novo: str, rotulo: str) -> str:
    n = html.count(antigo)
    assert n == 1, f"camada_numeros_certos: trecho '{rotulo}' encontrado {n} vez(es), esperado 1"
    return html.replace(antigo, novo, 1)


def aplicar(html: str) -> str:
    t = _troca
    # 1. Modelo de cálculo: as canceladas ficam fora do recorte dos totais.
    html = t(html, "l=c.filter(e=>i(e.date)),u=new Set(",
             "vd=new Set(ehOutras?[]:(e.events||[]).filter(e=>e.type===`Tornado sem efeito`&&e.validation===`conferido`)"
             ".flatMap(e=>Array.isArray(e.decisoesVinculadas)?e.decisoesVinculadas:[])),"
             "l=c.filter(e=>i(e.date)&&!(vd.has(e.id)&&e.merit!==`indeferido`)),u=new Set(", "modelo: canceladas fora dos totais")
    html = t(html, "{let e=new Set((t.card===`refeitos`?f:p).map(e=>e.act||e.suggestedAct));h=c.filter(t=>t.act&&e.has(t.act))}",
             "{let e=new Set((t.card===`refeitos`?f:p).map(e=>e.act||e.suggestedAct)),"
             "q=t.card===`semEfeito`?c.filter(e=>decSeSet.has(e.id)):[];"
             "h=q.length?q:c.filter(t=>t.act&&e.has(t.act)&&!vd.has(t.id))}", "modelo: lista do cartão")
    # 2. Selo da decisão cancelada, com a data do ato que a cancelou.
    html = t(html, "function resultPill(r){\n",
             "function canceladaEm(r){if(!r)return '';const ev=data.events||[];"
             "if(canceladaEm.de!==ev){canceladaEm.de=ev;canceladaEm.mapa=new Map();for(const e of ev)"
             "if(e.type==='Tornado sem efeito'&&e.validation==='conferido')for(const id of e.decisoesVinculadas||[])canceladaEm.mapa.set(id,e.date);}"
             "return canceladaEm.mapa.get(r.id)||'';}\n"
             "function resultPill(r){\n"
             " const cancel=canceladaEm(r);if(cancel)return `<span class=\"res-pill is-neu\" aria-label=\"Tornada sem efeito em ${esc(dt(cancel))}\">"
             "Sem efeito · ${esc(dt(cancel))}</span>`;\n", "selo da decisão cancelada")
    html = t(html, "const meritBadge=r=>'<span class=\"badge '+", "const meritBadge=r=>canceladaEm(r)?resultPill(r):'<span class=\"badge '+",
             "selo nas tabelas")
    html = t(html, "   ?`${defN?`<span class=\"res-pill is-pos\"",
             "   ?canceladaEm(r)?`<span class=\"res-pill is-neu\">${x.items.length} sem efeito</span>`:`${defN?`<span class=\"res-pill is-pos\"",
             "selo da resenha no cartão")
    html = t(html, "$('#resultCount').textContent=`${rows.length} ${S.validation==='pendente'?",
             "$('#resultCount').textContent=`${rows.length} ${rows.length&&rows.every(canceladaEm)?(rows.length===1?'decisão tornada sem efeito':'decisões tornadas sem efeito'):S.validation==='pendente'?",
             "contagem da lista de canceladas")
    # 3. Classe: mesma regra da base.
    html = t(html, " if(/^[A-F]$/.test(df)&&/^[A-F]$/.test(dtTo)){\n  if(df<dtTo)return",
             " if(!df&&/^[A-F]$/.test(dtTo)&&det.classe_anterior_nao_lida)return {from:'',to:dtTo,transition:`? → ${dtTo}`,status:dtTo,"
             "label:`Classe ${dtTo}`,reason:'ok',note:`Progressão vertical com destino ${dtTo}; classe anterior não lida na extração, conferir no PDF.`};\n"
             " if(/^[A-F]$/.test(df)&&/^[A-F]$/.test(dtTo)){\n  if(df!==dtTo)return", "classe: qualquer uma para qualquer outra")
    html = t(html, "note:`Sequência sem avanço ou invertida (${df} → ${dtTo}); mantida para conferência.`",
             "note:`Mesma classe dos dois lados (${df} → ${dtTo}); mantida para conferência.`", "classe: aviso de classe igual")
    html = t(html, "(ex.: regressão D → B, níveis iguais C → C ou letra fora de A–F)", "(ex.: classes iguais C → C ou letra fora de A–F)",
             "classe: descrição")
    html = t(html, "aponta sequência invertida, igual ou fora de A–F", "aponta classe igual dos dois lados ou fora de A–F", "classe: legenda")
    return html
