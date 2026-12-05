"""Gerador da Fila Enxuta de Conferência ("Só o que travou", agrupado por ato/resenha).

Princípios:
- 100% gratuito e LGPD-safe: nunca inclui nomes, matrículas, CPFs ou números de processo.
- Agrupa todas as decisões retidas pelo motor ASD-STE100 por (Data, Página, Resenha, Eixo, Motivo)
  e ordena das maiores resenhas para as menores, permitindo resolver blocos inteiros em poucos cliques.
- Gera link clicável direto para a página exata do PDF oficial da A União (`...pdf#page=N`).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from ..leitura.regras_ste100 import DecisaoEntrada, validar_decisao_ste100


@dataclass(frozen=True)
class ItemFilaTravado:
    data: str
    pagina: int | None
    resenha: str
    eixo: str
    subeixo: str
    qtd_linhas_travadas: int
    motivo_principal: str
    link_pagina_oficial: str


def _montar_link_pagina(url: str | None, pagina: int | None) -> str:
    u = str(url or "").strip()
    if not u:
        return ""
    if pagina and "#page=" not in u:
        return f"{u}#page={int(pagina)}"
    return u


def gerar_fila_travados(linhas_entrada: Iterable[dict]) -> list[ItemFilaTravado]:
    """Filtra apenas decisões retidas pelo motor ASD-STE100 e agrupa por ato/resenha."""
    grupos: dict[tuple[str, int | None, str, str, str, str, str], int] = defaultdict(int)
    for item in linhas_entrada:
        dec = DecisaoEntrada(
            eixo=item.get("eixo"),
            subeixo=item.get("subeixo"),
            resultado=item.get("resultado"),
            grupo=item.get("grupo"),
            valor_anterior=item.get("anterior"),
            valor_novo=item.get("novo"),
            orgao_emissor=item.get("orgao"),
            vinculo_gediv_comprovado=bool(item.get("vinculo_gediv_comprovado", True)),
            texto_ato=str(item.get("texto_ato") or ""),
        )
        res = validar_decisao_ste100(dec)
        if res.status != "RETER":
            continue
        dt = str(item.get("data") or "")[:10]
        pag = int(item["pagina"]) if item.get("pagina") not in (None, "") else None
        resenha = str(item.get("resenha") or "Sem resenha").strip()
        eixo = res.eixo or str(item.get("eixo") or "Não classificado")
        subeixo = res.subeixo or str(item.get("subeixo") or "Não classificado")
        motivo = "; ".join(res.motivos)
        link = _montar_link_pagina(item.get("url"), pag)
        grupos[(dt, pag, resenha, eixo, subeixo, motivo, link)] += 1

    saida = [
        ItemFilaTravado(
            data=dt,
            pagina=pag,
            resenha=resenha,
            eixo=eixo,
            subeixo=subeixo,
            qtd_linhas_travadas=qtd,
            motivo_principal=motivo,
            link_pagina_oficial=link,
        )
        for (dt, pag, resenha, eixo, subeixo, motivo, link), qtd in grupos.items()
    ]
    saida.sort(key=lambda x: (-x.qtd_linhas_travadas, x.data, x.pagina or 0, x.resenha))
    return saida


def exportar_fila_xlsx(itens: list[ItemFilaTravado], destino: str | Path, titulo_aba: str = "Fila Travados (Por Ato)") -> Path:
    """Exporta a fila enxuta de conferência para Excel (.xlsx) sem dados pessoais."""
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = titulo_aba[:31]

    cabecalhos = [
        "Prioridade",
        "Data do DOE",
        "Página",
        "Resenha / Ato",
        "Eixo",
        "Subeixo / Modalidade",
        "Linhas Travadas",
        "Motivo (Trava Erro 0)",
        "Abrir Página Oficial do DOE",
        "Status da Conferência (Ylena)",
    ]
    ws.append(cabecalhos)

    fill_hdr = PatternFill(start_color="1F3864", end_color="1F3864", fill_type="solid")
    font_hdr = Font(bold=True, color="FFFFFF", size=11)
    for col_idx in range(1, len(cabecalhos) + 1):
        c = ws.cell(row=1, column=col_idx)
        c.fill = fill_hdr
        c.font = font_hdr
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for idx, it in enumerate(itens, start=1):
        row_num = idx + 1
        ws.append([
            idx,
            it.data,
            it.pagina if it.pagina is not None else "",
            it.resenha,
            it.eixo,
            it.subeixo,
            it.qtd_linhas_travadas,
            it.motivo_principal,
            it.link_pagina_oficial,
            "PENDENTE",
        ])
        if it.link_pagina_oficial:
            link_cell = ws.cell(row=row_num, column=9)
            link_cell.hyperlink = it.link_pagina_oficial
            link_cell.font = Font(color="0563C1", underline="single")

    # Linha de total
    total_row = len(itens) + 2
    ws.cell(row=total_row, column=1, value="TOTAL").font = Font(bold=True)
    ws.cell(row=total_row, column=4, value=f"{len(itens)} atos/blocos na fila").font = Font(bold=True)
    tot_cell = ws.cell(row=total_row, column=7, value=f"=SUM(G2:G{total_row - 1})" if itens else 0)
    tot_cell.font = Font(bold=True)

    larguras = [11, 13, 9, 28, 22, 24, 15, 42, 48, 24]
    for i, w in enumerate(larguras, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
    ws.freeze_panes = "A2"

    out = Path(destino)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out
