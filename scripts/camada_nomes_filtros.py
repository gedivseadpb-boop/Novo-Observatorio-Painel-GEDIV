"""Camada "nomes e filtros" do painel unificado (22/12/2026): ERR-06, ERR-07 e ERR-14 do Documento Único do projeto.

Aplicada por `scripts/construir_painel_unificado.py` depois da camada de números certos. Só texto e filtro: não toca no
cabeçalho nem cria cor.

1. DEC-05: STF é sempre SFT e TEC. ADM (e variações) é AST. Saem as duas opções "sem grupo confirmado"; o registro que
   ainda chegar com essa marca conta no grupo certo. Se a publicação citar DOIS grupos (conflito real), nada é adivinhado:
   conta como "Grupo não informado no Diário", opção que só aparece quando existe algum caso.
2. DEC-07: os serviços de Tempo de Serviço aparecem só pelo nome. O código TS continua por dentro, sem aparecer.
3. Avisos antigos: saem os que diziam que o catálogo ainda estava incompleto.
"""
from __future__ import annotations

import re


def _troca(html: str, antigo: str, novo: str, rotulo: str, vezes: int = 1) -> str:
    n = html.count(antigo)
    assert n == vezes, f"camada_nomes_filtros: trecho '{rotulo}' encontrado {n} vez(es), esperado {vezes}"
    return html.replace(antigo, novo)


def aplicar(html: str) -> str:
    t = _troca
    # 1. Grupos.
    html, n = re.subn(r"'PENDENTE:(?:TEC\. ADM|STF)': '[^']*', ", "", html)
    assert n == 2, f"camada_nomes_filtros: nomes dos grupos pendentes encontrados {n} vez(es), esperado 2"
    html = t(html, "function painelSoEixos(d){",
             "function grupoCerto(r){if(!String(r.group||'').startsWith('PENDENTE:'))return r;"
             "const e=String(r.groupExpression||r.group.slice(9)).normalize('NFD').replace(/[\\u0300-\\u036f]/g,'').toUpperCase(),"
             "stf=/\\bSTF\\b/.test(e)&&!/SUPREMO TRIBUNAL/.test(e),adm=/\\bTEC(NIC[OA])?\\.?\\s*-?\\s*(DE\\s+)?ADM/.test(e);"
             "r.group=e.includes('|')||stf===adm?'':stf?'SFT':'AST';return r;}\n"
             "function painelSoEixos(d){", "grupo certo do registro")
    html = t(html, "}d.rows=rows;d.otherPublications=", "}rows.forEach(grupoCerto);d.rows=rows;d.otherPublications=", "uso do grupo certo")
    html = t(html, "const GROUP_ALIASES={'TEC-ADM':'AST','TEC. ADM':'AST',",
             "const GROUP_ALIASES={'TEC-ADM':'AST','TEC. ADM':'AST','PENDENTE:TEC. ADM':'AST','STF':'SFT','PENDENTE:STF':'SFT',", "apelidos dos grupos")
    html = t(html, "emptyRows=gCounts.filter(x=>x.count===0);",
             "emptyRows=gCounts.filter(x=>x.count===0&&(x.id!=='NAO_INFORMADO'||S.group===x.id));", "opção vazia do grupo não informado")
    html = t(html, "else if(k==='grupo')base=[...Object.keys(groupNames)];",
             "else if(k==='grupo')base=Object.keys(groupNames).filter(g=>g!=='NAO_INFORMADO'||vistos.has(g)||vistos.has('')||sel.includes(g));",
             "opção vazia no filtro inteligente")
    # 2. Serviços só pelo nome.
    html = t(html, "Os oito grupos de Tempo de Serviço (TS-01 a TS-07 e Abono de Permanência) · clique para filtrar",
             "Os oito serviços de Tempo de Serviço, com o Abono de Permanência · clique para filtrar", "subtítulo dos serviços")
    html = t(html, "Tempo de Serviço (TS-01 a TS-07 e Abono de Permanência)</h3>", "Tempo de Serviço (com o Abono de Permanência)</h3>",
             "título do histórico")
    html, n = re.subn(r'(<option value="(TS-0[1-7]|ABONO_PERMANENCIA)">)\2 · ', r"\1", html)
    assert n == 8, f"camada_nomes_filtros: opções de serviço encontradas {n} vez(es), esperado 8"
    # 3. Avisos antigos.
    html = t(html, '<small class="field-hint">Catálogo em complementação</small>',
             '<small class="field-hint">17 grupos do PCCR, mais o Grupo Especial</small>', "dica do grupo")
    html = t(html, '<div class="service-note">Grupos e códigos dependem de confirmação documental.</div>', "", "nota dos grupos")
    html = t(html, "Um serviço sem registros nesta amostra está com <b>cobertura pendente</b>, não com inexistência comprovada.",
             "Um serviço com zero não teve decisão confirmada no período escolhido. Isso não prova que não houve publicação.", "nota da cobertura")
    return html
