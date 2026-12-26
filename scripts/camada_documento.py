"""Documento ≠ Processo na tela (PILOTO-10D, C, 22/12/2026).

Quando a tabela imprime "Nº do Documento" (021/2025 de 09/01, 076 de 11/02), a tela dizia só "Não transcrito". Agora mostra
"Documento SDS-OFI-2026/00053". Quando o número do processo saiu fora do padrão (024 de 13/01), mostra "Impresso como ...".
O campo Processo continua vazio: nada é convertido. O Excel e o CSV ganham a coluna Documento.
"""
import re

FUNCAO = """function procTxt(r,vazio){if(r&&r.process)return r.process;const d=r&&r.document;
 return d?(r.processState==='NAO_PUBLICADO'?'Documento ':'Impresso como ')+d:vazio;}
function refNum(r){return String((r&&(r.process||r.document))||'').trim().toUpperCase();}
function refCnt(rows){return new Set(rows.map(refNum).filter(Boolean)).size;}
function docNota(rows){const n=new Set(rows.filter(r=>!r.process&&r.document&&r.processState==='NAO_PUBLICADO').map(refNum)).size;return n?` · inclui ${n} ${n===1?'documento':'documentos'}`:'';}
"""


def aplicar(html: str) -> str:
    assert "function procTxt(" not in html, "camada_documento aplicada duas vezes"
    padrao = re.compile(r"\b(r|x)\.process\|\|('Não transcrito'|'—'|NAO_EXTRAIDO|'Processo não transcrito'|'')(?=[)}\],])")
    html, n = padrao.subn(lambda m: m.group(0) if m.group(2) == "''" else f"procTxt({m.group(1)},{m.group(2)})", html)
    assert n >= 8, f"pontos de processo na tela: {n}"
    alvo = "{id:'processo',titulo:'Processo',largura:24,v:r=>procTxt(r,'Não transcrito')},"
    assert html.count(alvo) == 1, "coluna Processo da exportação não encontrada"
    html = html.replace(alvo, "{id:'processo',titulo:'Processo',largura:24,v:r=>r.process||(r.document?'Não publicado':'Não transcrito')},\n"
                              " {id:'documento',titulo:'Documento',largura:24,v:r=>r.document||''},")
    # Quadro estreito da lateral: "Doc." (a palavra inteira quebrava no meio); o título ao passar o mouse continua completo.
    celula = '">${esc(procTxt(x,NAO_EXTRAIDO))}</td>'
    assert html.count(celula) == 1, "célula do processo na lateral não encontrada"
    html = html.replace(celula, '">${esc(procTxt(x,NAO_EXTRAIDO).replace(/^Documento /,"Doc. "))}</td>')
    # 22/12/2026 (responsável): o Nº do Documento é uma variação do número do processo. Quem procura por ele tem de achar a pessoa, na
    # busca geral, no filtro Processo e na busca da janela. O número continua identificado como documento e não soma em Processos.
    for velho, novo in (("[e.resenha,e.process,e.server,", "[e.resenha,e.process,e.document,e.server,"),
                        ("processo:r=>String(r.process||'').trim()||FX_NI", "processo:r=>String(r.process||r.document||'').trim()||FX_NI"),
                        ("[dt(r.date),r.resenha,r.process,r.server,", "[dt(r.date),r.resenha,r.process,r.document,r.server,")):
        assert html.count(velho) == 1, f"ponto de busca não encontrado: {velho}"
        html = html.replace(velho, novo)
    # DEC-38 (22/12/2026): no card Processos, um Nº do Documento soma como um, mesmo com várias pessoas, e a legenda avisa.
    for velho, novo, vezes in (
            ("String(i.process||'').trim().toUpperCase()", "refNum(i)", 1), ("String(x.process||'').trim().toUpperCase()", "refNum(x)", 1),
            ("const p=String(r.process||'').trim().toUpperCase();if(!p)continue;", "const p=refNum(r);if(!p)continue;", 1),
            ("procCnt=uniq(rows,'process')", "procCnt=refCnt(rows)", 1), ("uniq(prog,'process')", "refCnt(prog)", 1),
            ("uniq(vert,'process')", "refCnt(vert)", 1), ("new Set(rs.map(x=>x.process).filter(Boolean)).size", "refCnt(rs)", 1),
            ("${procCnt===1?'processo identificado':'processos identificados'}`", "${procCnt===1?'processo identificado':'processos identificados'}${docNota(rows)}`", 1),
            ("sem resultado`:''}`:'processos identificados';", "sem resultado`:''}${m.documentosNota||''}`:'processos identificados';", 1),
            ("np=row=>{let raw=String(row.process??``)", "np=row=>{let raw=String(row.process||row.document||``)", 1),
            ("m={processes:pMap.size,", "nDoc=new Set(l.filter(e=>!e.process&&e.document&&e.processState===`NAO_PUBLICADO`).map(e=>e.document)).size,"
             "m={documentosNota:nDoc?` · inclui ${nDoc} ${nDoc===1?`documento`:`documentos`}`:``,processes:pMap.size,", 1),
            ("t.card===`processes`)h=l.filter(e=>!!e.process)", "t.card===`processes`)h=l.filter(e=>!!(e.process||e.document))", 1),
            ("(r.process||'sem-id-'+r.id)", "(r.process||r.document||'sem-id-'+r.id)", 1),
            ("...uxProcMetrics(rows),", "...uxProcMetrics(rows),documentosNota:docNota(rows),", 1)):
        assert html.count(velho) == vezes, f"contagem de processos: {velho} aparece {html.count(velho)}x"
        html = html.replace(velho, novo)
    ancora = "function enrichVerticalLevels(rows){"
    assert html.count(ancora) == 1, "ponto de inserção não encontrado"
    return html.replace(ancora, FUNCAO + ancora)
