"""Painel Diário Oficial | GEDIV — fluxo completo.

    python -m observatorio.operacao executar PASTA_OU_ARQUIVO.pdf [--data AAAA-MM-DD] [--url URL_OFICIAL]
        importa o(s) PDF(s), lê (texto e OCR) e classifica; os registros ficam PENDENTES de revisão
    python -m observatorio.operacao executar          # sem origem: lê e classifica o que já está no acervo
    python -m observatorio.operacao validar-real ARQUIVO.pdf --data AAAA-MM-DD --url URL_OFICIAL --saida relatorio.json --amostra amostra.txt
        validação com PDF OFICIAL: executa o fluxo e grava um relatório SEM dados pessoais (versionável)
        e, se pedido, uma amostra PRIVADA para a conferência humana contra o PDF
    python -m observatorio.operacao ouro --pdfs PASTA_COM_PDFS_OFICIAIS [--manifesto docs/validacao/conjunto_ouro.json] [--saida rel.json]
        conjunto-ouro: roda o fluxo real em cada edição do manifesto (PDFs localizados pelo SHA-256) e compara com o
        resultado esperado; saída 1 em caso de regressão. Relatório sem dados pessoais.
    python -m observatorio.operacao corpus --pdfs PASTA --esperado-privado ARQUIVO.json [--saida rel.json]
        corpus de PDFs difíceis: precisão POR CAMPO contra o esperado conferido visualmente (arquivo PRIVADO,
        fora do repositório); relatório só com contagens e percentuais
    python -m observatorio.operacao demonstracao --dados dados-demo
        cria uma base de DEMONSTRAÇÃO com documentos SINTÉTICOS (pessoas e processos fictícios)
    python -m observatorio.operacao publicar-snapshot-publico --dados PASTA [--saida ARQUIVO.json]
        gera, valida (limiar >= 5, sem PII) e grava atomicamente snapshot_publico.json para consulta pública
    python -m observatorio.operacao gerar-candidato-snapshot --dados PASTA
        F-04: gera só o CANDIDATO (snapshot_publico.candidato.json); a consulta pública não muda
    python -m observatorio.operacao promover-snapshot-publico --dados PASTA --responsavel NOME --justificativa TEXTO [--gerar]
        F-04: promove o candidato a snapshot público, com registro na trilha de auditoria
    python -m observatorio.operacao revogar-snapshot-publico --dados PASTA --responsavel NOME --justificativa TEXTO
        F-04: retira o snapshot público na hora (a API pública passa a responder 503), com auditoria
    python -m observatorio.operacao backup --dados PASTA --saida PASTA_BACKUPS [--leve | --completo] [--drive-dir PASTA] [--retencao] [--simular] [--estimar]
        backup CIFRADO (AES-256-GCM; frase-senha em GEDIV_BACKUP_CHAVE ou GEDIV_BACKUP_CHAVE_ARQUIVO); --leve omite acervo/ de PDFs
    python -m observatorio.operacao verificar-backup --pasta PASTA_BACKUPS | --arquivo X.gedivbak
        restaura o último backup em pasta temporária, confere SHA-256 e contagens, e apaga a pasta temporária
    python -m observatorio.operacao restaurar --arquivo X.gedivbak --destino PASTA_NOVA
        restaura só em pasta nova, confere manifesto/SHA-256/integrity_check e encerra as sessões
    python -m observatorio.operacao rotina-diaria --dados PASTA
        rotina completa e multiplataforma: coleta, reverificação, leitura/OCR, classificação, candidato, CSV e backup
    python -m observatorio.operacao conferir-ambiente / conferir-cobertura / conferir-estabilidade --dados PASTA
        as três conferências da rotina: ferramentas de leitura, processo impresso sem decisão, e linha já lida que mudou sozinha
    python -m observatorio.operacao configurar-revisao --autor USUARIO --dados PASTA
    python -m observatorio.operacao gerar-revisao --dados PASTA / aplicar-revisao --dados PASTA
        revisão pela planilha PASTA/revisao/revisao-pendente.xlsx (Excel ou Drive), aplicada com auditoria
    python -m observatorio.operacao exportar-preliminar --inicio AAAA-MM-DD --fim AAAA-MM-DD --dados PASTA --saida ARQ.json
        agregados PRELIMINARES (em conferência, sem dado individual) para o site público, só com autorização (D-16)
    python -m observatorio.operacao exportar-publico --inicio AAAA-MM-DD --dados PASTA --saida ARQ.json
        site COM DADOS (D-37): nome, processo e cargo; matrícula só com os 2 últimos dígitos; só decisões confirmadas
    python -m observatorio.operacao diagnostico-painel --dados PASTA
        diagnóstico de jan/2026 até hoje: cobertura por mês, funil até o site, campos vazios, repetições (só contagens)
    python -m observatorio.operacao lupa-leitura --dados PASTA
        lupa da leitura: confere cada decisão pela estrutura da resenha e compara com a regra de hoje (só contagens)
    python -m observatorio.operacao segundo-leitor --dados PASTA [--limite N]
        segundo motor de OCR (PaddleOCR leve) nas decisões que a lupa segura por falta de concordância; banco só leitura
    python -m observatorio.operacao diagnostico-desconhecidos --dados PASTA
        o que são modalidade pendente, subcategoria pendente, grupo não informado e "sem nível A–F" (só contagens)
    python -m observatorio.operacao variacoes-tec --dados PASTA
        variações de "TEC. ADM" (cargo e expressão) e planilha só com os cargos lidos apenas como "TEC" (privada)
    python -m observatorio.operacao consolidar-gabarito [--entrada PASTA] --dados PASTA
        junta as planilhas de conferência respondidas num gabarito único (treino/gabarito-conferencias.xlsx)
    python -m observatorio.operacao atualizar-base-conferencia [--arquivo duvidas-para-conferir.xlsx] --dados PASTA
        acrescenta na base de conferência (Drive) as decisões novas; nunca muda linha que já está lá (privada)
    python -m observatorio.operacao baixar-base-conferencia --dados PASTA
        copia do Drive a planilha mãe de conferência (GOOGLE_TOKEN; sem token não faz nada)
    python -m observatorio.operacao subir-base-conferencia --dados PASTA
        regrava no Drive a planilha mãe (só se ninguém mexeu nela durante a coleta) e regras-aprendidas.xlsx
    python -m observatorio.operacao aprender --dados PASTA
    python -m observatorio.operacao completar-matriculas --dados PASTA
        padrões dispensados (20 SIM, nenhum NAO), correções aprendidas (3x) e placar mensal
    python -m observatorio.operacao restaurar-conferidos --dados PASTA
        devolve à base o valor que ela conferiu quando uma releitura leu pior (com auditoria; só contagens na saída)
    python -m observatorio.operacao verificar-gabarito --dados PASTA
        compara a base com TODAS as linhas conferidas; código 0 só com erro 0 (trava do envio do painel)
    python -m observatorio.operacao medir-precisao --arquivo PLANILHA.xlsx --dados PASTA
        precisão do leitor por campo contra a conferência humana (aba "corrigida"); só lê o banco
    python -m observatorio.operacao amostra-auditoria --limite 30 --dados PASTA
        amostra sorteada de linhas de confiança ALTA para conferir SIM/NAO (valida a confiança)
    python -m observatorio.operacao gerar-duvidas --dados PASTA
        planilha diária (.xlsx com listas em colapso e coluna Motivo) e CSVs de dúvidas (privada)
    python -m observatorio.operacao aplicar-duvidas --arquivo ARQ.xlsx --autor USUARIO --dados PASTA
        aplica respostas da planilha diária ou CSV de dúvidas com trava de versão e auditoria
    python -m observatorio.operacao copiar-edicao --data AAAA-MM-DD --dados PASTA
        copia o PDF da edição do acervo para PASTA/exportacao (para enviar ao chat de Resoluções)
    python -m observatorio.operacao reler-edicoes --inicio AAAA-MM-DD --fim AAAA-MM-DD --dados PASTA
        relê as edições do período com o leitor atual; depois rode "executar" para reclassificar
    python -m observatorio.operacao mostrar-ato NUMERO/ANO --dados PASTA
        texto guardado de uma resenha (só leitura; contém nomes; uso privado)
    python -m observatorio.operacao relatorio-republicacao --dados PASTA
        contagens de republicações (antes e depois de contar uma vez), sem dados pessoais
    python -m observatorio.operacao selecionar-treino --dados PASTA [--limite 20]
        as edições mais difíceis (OCR, alertas, conflitos, campos faltando) para a conferência de treino
    python -m observatorio.operacao abrir-treino --dados PASTA --limite N
        abre a ficha completa e o PDF da edição N, na página da 1ª decisão com alerta (só no PC da responsável)
    python -m observatorio.operacao ficha-treino --dados PASTA --limite N
        ficha COMPLETA (com nomes e matrículas, só no PC da responsável) da edição N da seleção de treino
    python -m observatorio.operacao exportar-csv --dados PASTA
        CSV diário em PASTA/exportacao: completo (interno) e público (só conferidos, iniciais e matrícula mascarada)
    python -m observatorio.operacao agendar-windows --dados PASTA [--aplicar]
        mostra (ou, com --aplicar, cria no Windows) as tarefas diárias de 09:04 e 14:04 no Agendador de Tarefas
    python -m observatorio.operacao prova-coleta --dados PASTA --saida prova-p0-1.json [--data AAAA-MM-DD]
        P0-1 num só comando: sonda, coleta do dia, leitura/classificação, cobertura e reexecução (idempotência);
        relatório sem dados pessoais. 0 = aprovado; 3 = com pendências; 4 = fonte inacessível; 1 = reprovado

Aquisição dos PDFs oficiais (Etapa 05):
    python -m observatorio.operacao sonda --fonte auniao [--saida sonda.json]
        descobre a edição mais recente na página oficial, baixa o PDF num diretório temporário VAZIO e verifica
        integridade (Content-Length, %%EOF, startxref, páginas) e SHA-256. Saída 0 = download íntegro; 4 = bloqueado.
    python -m observatorio.operacao coletar-dia --data 2026-11-07 [--dry-run] [--limite N]
    python -m observatorio.operacao coletar-intervalo --inicio 2026-11-04 --fim 2026-11-12 [--dry-run] [--limite N]
        descobre (edições recentes + listagens mensais) e baixa só o período; repetir não duplica nada.
        Intervalos acima de 31 dias são recusados: a carga histórica é da Etapa 06.
        --contingencia MANIFESTO.json usa arquivos obtidos por outro meio (procedência registrada como contingência).
    python -m observatorio.operacao cobertura --inicio 2026-01-01 --fim 2026-11-12 [--saida cobertura.json]
        manifesto de cobertura dia a dia com lacunas explícitas, o escopo de fontes e a procedência de cada arquivo.
    python -m observatorio.operacao reabrir --fonte auniao --inicio 2026-01-01 --fim 2026-11-12 --responsavel NOME --justificativa TEXTO
        reabre (auditado) publicações com tentativas esgotadas; nada é reaberto automaticamente.
    python -m observatorio.operacao liberar-fonte --fonte auniao --responsavel NOME --justificativa TEXTO
        encerra (auditado) uma suspensão da fonte por recusa (403/429, robots, bloqueio) antes do prazo.
Códigos de saída (observatorio/operacao/saida.py), para agendadores:
    0 = sucesso integral; 1 = falha (erro ou divergência: exige intervenção); 2 = erro de uso;
    3 = concluído com pendências (dados gravados; retomar ou revisar); 4 = não executado / fonte inacessível.
    executar e validar-real: 1 se houver importação recusada, leitura em ERRO (também de execuções anteriores ainda
    não refeitas) ou arquivo que a classificação não processou; 3 se houver páginas pendentes ou fila.
    Retomada: python -m observatorio.operacao executar --refazer-pendentes

Depois: python -m observatorio.web --dados PASTA
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from . import fluxo, saida


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="observatorio.operacao", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comando", choices=["executar", "demonstracao", "publicar-snapshot-publico", "gerar-candidato-snapshot",
                                        "promover-snapshot-publico", "revogar-snapshot-publico", "backup", "verificar-backup", "restaurar",
                                        "rotina-diaria", "exportar-csv", "exportar-preliminar", "exportar-painel", "enviar-nuvem", "exportar-publico", "descartar-pdfs", "diagnostico", "conferir-planilha", "conferir-leituras", "releitor-ia", "conferir-ambiente", "conferir-cobertura", "conferir-estabilidade", "conferir-colunas", "reler-celulas", "outras-licencas", "reanalisar", "triagem", "selecionar-treino", "diagnostico-desconhecidos", "diagnostico-painel", "lupa-leitura", "segundo-leitor", "mostrar-ato", "reler-edicoes", "tentativas", "copiar-edicao", "gerar-duvidas", "amostra-auditoria", "medir-precisao", "consolidar-gabarito", "atualizar-base-conferencia", "verificar-gabarito", "restaurar-conferidos", "aplicar-correcoes-painel", "baixar-base-conferencia", "subir-base-conferencia", "aprender", "completar-matriculas", "aplicar-duvidas", "variacoes-tec", "relatorio-republicacao", "ficha-treino", "abrir-treino", "gerar-revisao", "aplicar-revisao", "configurar-revisao", "agendar-windows", "prova-coleta", "validar-real", "ouro", "corpus",
                                        "sonda", "coletar-dia", "coletar-intervalo", "cobertura", "reabrir", "liberar-fonte"])
    ap.add_argument("origem", nargs="?")
    ap.add_argument("--dados", default="dados")
    ap.add_argument("--data", type=date.fromisoformat)
    ap.add_argument("--url")
    ap.add_argument("--saida", help="validar-real: arquivo JSON do relatório sem dados pessoais")
    ap.add_argument("--amostra", help="validar-real: arquivo de texto PRIVADO para a conferência humana")
    ap.add_argument("--pdfs", help="ouro: pasta com os PDFs oficiais (fora do repositório)")
    ap.add_argument("--manifesto", help="ouro: manifesto do conjunto-ouro")
    ap.add_argument("--rever-avisos", action="store_true", help="conferir-colunas: só tira do relatório o que a leitura múltipla já resolveu")
    ap.add_argument("--refazer-pendentes", action="store_true",
                    help="executar: relê os arquivos com leitura em ERRO ou com páginas pendentes (retomada)")
    ap.add_argument("--esperado-privado", help="corpus: arquivo PRIVADO com os valores esperados por campo")
    ap.add_argument("--fonte", action="append", choices=["auniao", "cge"],
                    help="aquisição e cobertura: fonte(s); padrão único em coleta.fontes.PADRAO (auniao)")
    ap.add_argument("--responsavel", help="reabrir / liberar-fonte: quem decide (fica na trilha de auditoria)")
    ap.add_argument("--justificativa", help="reabrir / liberar-fonte: por quê (fica na trilha de auditoria)")
    ap.add_argument("--inicio", type=date.fromisoformat)
    ap.add_argument("--fim", type=date.fromisoformat)
    ap.add_argument("--limite", type=int, help="aquisição: máximo de downloads nesta execução")
    ap.add_argument("--ia", help="reanalisar: comando do assistente de IA no computador (ex.: \"claude -p\"); "
                                 "padrão: variável GEDIV_IA_COMANDO")
    ap.add_argument("--votos", type=int, default=2, help="reanalisar: leituras independentes por IA de cada caso")
    ap.add_argument("--dry-run", action="store_true", help="aquisição: só descobre e lista o que seria baixado")
    ap.add_argument("--reverificar", action="store_true", help="aquisição: consulta de novo publicações já baixadas")
    ap.add_argument("--contingencia", help="aquisição: manifesto JSON de arquivos obtidos por outro meio")
    ap.add_argument("--permitir-longo", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--aplicar", action="store_true", help="agendar-windows: cria as tarefas (somente no Windows)")
    ap.add_argument("--entrada", help="consolidar-gabarito: pasta com as planilhas respondidas (padrão: <dados>/revisao)")
    ap.add_argument("--arquivo", help="restaurar: arquivo .gedivbak; aplicar-revisao/aplicar-duvidas: planilha preenchida")
    ap.add_argument("--autor", help="configurar-revisao / aplicar-revisao / aplicar-duvidas: usuário da revisora (fica na auditoria)")
    ap.add_argument("--confirma-pdf", action="store_true", help="aplicar-duvidas: declara conferência no PDF ao importar CSV sem coluna Consultei_PDF")
    ap.add_argument("--destino", help="restaurar: pasta NOVA de destino")
    ap.add_argument("--pasta", help="verificar-backup: pasta onde ficam os arquivos gediv-*.gedivbak")
    ap.add_argument("--leve", action="store_true", help="backup: gera cópia diária leve (sem a pasta acervo/ de PDFs)")
    ap.add_argument("--completo", action="store_true", help="backup: inclui o acervo/ de PDFs (padrão quando não passa --leve); releitor-ia: relê todas as decisões, não só as em dúvida")
    ap.add_argument("--drive-dir", help="backup: pasta sincronizada do Google Drive para copiar o .gedivbak e .sha256")
    ap.add_argument("--retencao", action="store_true", help="backup: aplica retenção (14 diários + 4 semanais) após verificar o mais recente")
    ap.add_argument("--simular", action="store_true", help="backup --retencao: mostra o que seria apagado sem apagar nada")
    ap.add_argument("--estimar", action="store_true", help="backup: apenas estima o tamanho do backup diário leve e do completo (somente leitura)")
    ap.add_argument("--gerar", action="store_true", help="promover-snapshot-publico: gera o candidato antes de promover")
    ap.add_argument("--hashes", help="sonda: JSON {url_oficial: sha256} com hashes históricos para comparação")
    ap.add_argument("--guardar", help="sonda: pasta (fora do Git) onde copiar o PDF baixado")
    a = ap.parse_args(argv)
    if a.comando in ("gerar-revisao", "aplicar-revisao", "configurar-revisao"):
        from . import revisao_planilha as RP
        if a.comando == "configurar-revisao":
            r = RP.configurar(a.dados, a.autor)
        elif a.comando == "gerar-revisao":
            r = RP.gerar(a.dados)
        else:
            r = RP.aplicar(a.dados, a.arquivo, a.autor)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return saida.CONCLUIDO_COM_PENDENCIAS if r.get("recusadas") else saida.SUCESSO
    if a.comando == "variacoes-tec":
        from . import duvidas_csv
        print(json.dumps(duvidas_csv.variacoes_tec(a.dados), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "baixar-base-conferencia":
        from . import drive_base
        try:
            r = drive_base.baixar(a.dados)
        except drive_base.ErroDrive as e:
            r = {"situacao": "FALHOU", "detalhe": str(e)}
        print(json.dumps(r, ensure_ascii=False))
        return saida.SUCESSO if r["situacao"] in ("BAIXADA", "SEM_TOKEN") else saida.FALHA
    if a.comando == "subir-base-conferencia":
        from . import aprendizado, drive_base
        try:
            r = drive_base.subir(a.dados)
            r["regras"] = drive_base.subir_regras(Path(a.dados) / aprendizado.PASTA / aprendizado.ARQUIVO)["situacao"]
        except drive_base.ErroDrive as e:
            r = {"situacao": "FALHOU", "detalhe": str(e)}
        print(json.dumps(r, ensure_ascii=False))
        return saida.SUCESSO if r["situacao"] in ("REGRAVADA", "SEM_NOVIDADE", "SEM_TOKEN", "NADA_BAIXADO", "EM_USO") \
            else saida.CONCLUIDO_COM_PENDENCIAS
    if a.comando == "completar-matriculas":
        from . import completar_matriculas, drive_base
        try:
            r = completar_matriculas.na_rotina(a.dados)
        except (drive_base.ErroDrive, ValueError, KeyError) as e:
            r = {"situacao": "FALHOU", "detalhe": str(e)}
        print(json.dumps(r, ensure_ascii=False))
        return saida.SUCESSO if r["situacao"] != "FALHOU" else saida.CONCLUIDO_COM_PENDENCIAS
    if a.comando == "aprender":
        from . import aprendizado
        r = aprendizado.aprender(a.dados)
        print(json.dumps({k: v for k, v in r.items() if k != "placar"}, ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "atualizar-base-conferencia":
        from . import base_conferencia
        r = base_conferencia.acrescentar(a.dados, a.arquivo)
        print(json.dumps({k: v for k, v in r.items()}, ensure_ascii=False, indent=2))
        return saida.SUCESSO if r["situacao"] in ("CRIADA", "ACRESCENTADAS", "SEM_NOVIDADE") else saida.CONCLUIDO_COM_PENDENCIAS
    if a.comando == "aplicar-correcoes-painel":
        from . import correcao_painel
        print(json.dumps(correcao_painel.aplicar(Path(a.dados) / "observatorio.sqlite3"), ensure_ascii=False))
        return 0
    if a.comando == "restaurar-conferidos":
        from . import gabarito_completo
        print(json.dumps(gabarito_completo.restaurar_da_conferencia(a.dados), ensure_ascii=False))
        return 0
    if a.comando == "verificar-gabarito":
        from . import base_conferencia, gabarito_completo
        pasta = base_conferencia.pasta_do_projeto()
        extras = [Path.home() / "Downloads"] + ([pasta] if pasta else [])
        r = gabarito_completo.verificar(a.dados, extras)
        print("\n".join(gabarito_completo.texto(r)))
        if r.get("situacao") == "OK":
            return saida.SUCESSO
        return saida.NAO_EXECUTADO if r.get("situacao") == "SEM_GABARITO" else saida.FALHA
    if a.comando == "consolidar-gabarito":
        from . import gabarito
        print(json.dumps(gabarito.consolidar(a.dados, a.entrada), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "medir-precisao":
        from . import precisao
        print(json.dumps(precisao.medir(a.arquivo, a.dados), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "amostra-auditoria":
        from . import duvidas_csv
        print(json.dumps(duvidas_csv.amostra_auditoria(a.dados, a.limite or 30), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "gerar-duvidas":
        from . import duvidas_csv
        print(json.dumps(duvidas_csv.gerar(a.dados), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "aplicar-duvidas":
        from . import duvidas_csv
        if not a.arquivo:
            ap.error("aplicar-duvidas exige --arquivo CAMINHO_DA_PLANILHA")
        r = duvidas_csv.aplicar(a.dados, a.arquivo, a.autor, confirma_pdf=a.confirma_pdf)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return saida.CONCLUIDO_COM_PENDENCIAS if r.get("recusadas") else saida.SUCESSO
    if a.comando == "copiar-edicao":
        from . import copiar_edicao
        if not a.data:
            print("informe --data AAAA-MM-DD")
            return saida.ERRO_DE_USO if hasattr(saida, "ERRO_DE_USO") else 2
        print(json.dumps(copiar_edicao.copiar(a.dados, a.data), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "tentativas":
        from . import tentativas
        if not (a.inicio and a.fim):
            print("informe --inicio AAAA-MM-DD e --fim AAAA-MM-DD")
            return saida.USO_INCORRETO
        print(json.dumps(tentativas.listar(a.dados, a.inicio, a.fim), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "reler-edicoes":
        from . import reler
        if not (a.inicio and a.fim):
            print("informe --inicio AAAA-MM-DD e --fim AAAA-MM-DD")
            return saida.USO_INCORRETO
        print(json.dumps(reler.reler(a.dados, a.inicio, a.fim), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "mostrar-ato":
        from . import mostrar_ato
        print(json.dumps(mostrar_ato.gerar(a.dados, a.origem or ""), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "diagnostico-painel":
        from . import diagnostico_painel
        arquivo, conteudo = diagnostico_painel.gravar(a.dados)
        print(conteudo)
        print(f"Relatório gravado em: {arquivo}  (sem nomes, matrículas ou processos; pode anexar na conversa)")
        return saida.SUCESSO
    if a.comando == "segundo-leitor":
        from . import segundo_leitor
        if not segundo_leitor.disponivel():
            print("o segundo leitor não está instalado (pacote rapidocr_onnxruntime)")
            return saida.NAO_EXECUTADO
        print(json.dumps(segundo_leitor.conferir(a.dados, a.limite), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "lupa-leitura":
        from . import lupa_confirmacao
        arquivo, conteudo = lupa_confirmacao.gravar(a.dados)
        print(conteudo)
        print(f"Relatório gravado em: {arquivo}  (sem nomes, matrículas ou processos; pode anexar na conversa)")
        return saida.SUCESSO
    if a.comando == "diagnostico-desconhecidos":
        from . import desconhecidos
        print(json.dumps(desconhecidos.gerar(a.dados), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "relatorio-republicacao":
        from . import republicacao_relatorio
        print(json.dumps(republicacao_relatorio.gerar(a.dados), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "selecionar-treino":
        from . import treino
        r = treino.selecionar(a.dados, a.limite or 20)
        print(treino.tabela(r) if r["edicoes"] else r["situacao"])
        return saida.SUCESSO
    if a.comando == "abrir-treino":
        from . import treino
        if not a.limite:
            ap.error("abrir-treino exige --limite N (a posição da edição na seleção)")
        print(json.dumps(treino.abrir(a.dados, a.limite), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "ficha-treino":
        from . import treino
        if not a.limite:
            ap.error("ficha-treino exige --limite N (a posição da edição na seleção)")
        print(treino.ficha(a.dados, a.limite))
        return saida.SUCESSO
    if a.comando == "exportar-preliminar":
        from . import preliminar
        if not a.saida:
            ap.error("exportar-preliminar exige --saida ARQUIVO.json")
        print(json.dumps(preliminar.exportar(a.dados, a.inicio, a.fim, a.saida), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "exportar-csv":
        from . import csv_diario
        print(json.dumps(csv_diario.exportar(a.dados), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "exportar-publico":
        from . import publico
        if not a.saida:
            ap.error("exportar-publico exige --saida ARQUIVO.json")
        try:
            print(json.dumps(publico.exportar(a.dados, a.inicio, a.fim, a.saida), ensure_ascii=False, indent=2))
        except ValueError as erro:                 # dado proibido ou conferência ausente: nada é gravado
            print(json.dumps({"situacao": "RECUSADO", "resultado": {"motivos": [str(erro)]}}, ensure_ascii=False, indent=2))
            return saida.FALHA
        return saida.SUCESSO
    if a.comando == "exportar-painel":
        from . import painel_drive
        if not a.saida:
            ap.error("exportar-painel exige --saida PASTA_DO_DRIVE")
        try:
            print(json.dumps(painel_drive.exportar(a.dados, a.saida, a.inicio, a.fim), ensure_ascii=False, indent=2))
        except ValueError as erro:                 # dado proibido ou duplicidade: nada é gravado
            print(json.dumps({"situacao": "RECUSADO", "resultado": {"motivos": [str(erro)]}}, ensure_ascii=False, indent=2))
            return saida.FALHA
        return saida.SUCESSO
    if a.comando == "enviar-nuvem":                # D-47: painel na Cloudflare (login), só o que passou na trava
        from ..nuvem import cloudflare as CF
        try:
            print(json.dumps(CF.enviar(a.dados), ensure_ascii=False, indent=2))
        except (CF.ErroNuvem, ValueError, AssertionError) as erro:   # nada novo vai ao ar; o painel anterior continua
            print(json.dumps({"situacao": "RECUSADO", "resultado": {"motivos": [str(erro)[:300]]}}, ensure_ascii=False, indent=2))
            return saida.FALHA
        return saida.SUCESSO
    if a.comando == "descartar-pdfs":
        from . import sem_acervo
        r = sem_acervo.descartar(a.dados, simular=a.simular)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return saida.CONCLUIDO_COM_PENDENCIAS if r["recusados_sha_divergente"] else saida.SUCESSO
    if a.comando == "triagem":
        from . import triagem
        print(json.dumps(triagem.triar(a.dados), ensure_ascii=False, indent=1))
        return saida.SUCESSO
    if a.comando == "reler-celulas":
        from ..leitura import releitura_celula
        r = releitura_celula.etapa_da_rotina(a.dados)
        sem_lista = bool((r.get("republicacao") or {}).get("lista_de_excecoes_ilegivel"))
        if sem_lista:
            r["resultado"] = {"motivos": ["a lista de exceções aprovadas pela responsável (publicacao/excecoes-republicacao.json) falta ou não abre: "
                                          "as republicações aprovadas ficaram fora da conta"]}
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return saida.CONCLUIDO_COM_PENDENCIAS if sem_lista else saida.SUCESSO
    if a.comando == "outras-licencas":
        from ..gerencias.gediv import outras_licencas
        r = outras_licencas.gravar(Path(a.dados) / "observatorio.sqlite3", Path(a.dados) / "acervo")
        falhas = sum(r["edicoes_com_falha_na_grade"].values())
        if falhas:
            r["resultado"] = {"motivos": [f"{falhas} edição(ões) com falha na releitura das Outras Licenças pela grade"]}
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return saida.CONCLUIDO_COM_PENDENCIAS if falhas else saida.SUCESSO
    if a.comando == "conferir-leituras":
        from . import concordancia
        print(json.dumps(concordancia.conferir(a.dados), ensure_ascii=False, indent=1))
        return saida.SUCESSO
    if a.comando == "conferir-cobertura":
        from . import cobertura
        r = cobertura.conferir(a.dados, cobertura.leitor_da_pagina(a.dados))
        sem_releitura = r["paginas_fracas"] - r["paginas_relidas"] - r["paginas_sem_pdf"]
        motivos = [f"{n} {texto}" for n, texto in ((len(r["sem_destino"]), "processo(s) impresso(s) sem decisão nem evento"),
                                                   (len(r["paginas_a_conferir"]), "página(s) fraca(s) em que o segundo leitor viu algo a mais"),
                                                   (sem_releitura, "página(s) fraca(s) sem a segunda leitura")) if n] + r["avisos"]
        if motivos:
            r["resultado"] = {"motivos": motivos}
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return saida.CONCLUIDO_COM_PENDENCIAS if motivos else saida.SUCESSO
    if a.comando == "conferir-estabilidade":
        from . import estabilidade
        r = estabilidade.conferir(a.dados)
        motivos = estabilidade.motivos(r)
        if motivos:
            r["resultado"] = {"motivos": motivos}
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return saida.CONCLUIDO_COM_PENDENCIAS if motivos else saida.SUCESSO
    if a.comando == "conferir-ambiente":
        from . import ambiente
        r = ambiente.conferir()
        if r["faltam"] or r["avisos"]:
            r["resultado"] = {"motivos": r["faltam"] + r["avisos"]}
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return saida.FALHA if r["faltam"] else saida.CONCLUIDO_COM_PENDENCIAS if r["avisos"] else saida.SUCESSO
    if a.comando == "conferir-colunas":
        from . import conferir_colunas
        r = conferir_colunas.rever_avisos(a.dados) if a.rever_avisos else conferir_colunas.conferir(a.dados)
        print(json.dumps({k: len(v) if isinstance(v, list) else v for k, v in r.items()}, ensure_ascii=False, indent=1))
        return saida.CONCLUIDO_COM_PENDENCIAS if r["divergencias"] or r["avisos"] else saida.SUCESSO
    if a.comando == "releitor-ia":
        from . import releitor_ia
        print(json.dumps(releitor_ia.reler(a.dados, todas=a.completo), ensure_ascii=False, indent=1))
        return saida.SUCESSO
    if a.comando == "reanalisar":
        from . import reanalise
        r = reanalise.reanalisar(a.dados, a.arquivo, a.ia, a.votos)
        dificeis = r["resultado"].get("CASO_DIFICIL", 0)
        if dificeis:
            r["motivos"] = [f"{dificeis} decisão(ões) sem consenso depois da reanálise: fora do painel, "
                            f"listadas em {reanalise.PASTA_CASOS}/{reanalise.ARQUIVO_CASOS}"]
        print(json.dumps({"situacao": "REANALISADO", "resultado": r}, ensure_ascii=False, indent=1))
        return saida.CONCLUIDO_COM_PENDENCIAS if dificeis else saida.SUCESSO
    if a.comando == "conferir-planilha":
        from . import conferencia_planilha
        if not a.arquivo:
            ap.error("conferir-planilha exige --arquivo PLANILHA.xlsx (baixada do Drive)")
        print(json.dumps(conferencia_planilha.conferir(a.dados, a.arquivo), ensure_ascii=False, indent=1))
        return saida.SUCESSO
    if a.comando == "diagnostico":
        from . import diagnostico
        print(json.dumps(diagnostico.diagnosticar(a.dados, a.inicio or date(2026, 11, 26), a.fim),
                         ensure_ascii=False, indent=1))
        return saida.SUCESSO
    if a.comando == "corpus":
        from . import corpus
        if not a.pdfs or not a.esperado_privado:
            ap.error("corpus exige --pdfs PASTA e --esperado-privado ARQUIVO")
        resultado = corpus.executar(a.pdfs, a.esperado_privado)
        if a.saida:
            with open(a.saida, "w", encoding="utf-8") as destino:
                json.dump(resultado, destino, ensure_ascii=False, indent=2)
        print(json.dumps(resultado, ensure_ascii=False, indent=2))
        return resultado["codigo_de_saida"]       # 0 só com o contrato inteiro avaliado e conferido
    if a.comando in ("sonda", "coletar-dia", "coletar-intervalo", "cobertura", "reabrir", "liberar-fonte"):
        from . import aquisicao
        from ..coleta.fontes import selecionar
        siglas = selecionar(a.fonte)
        if a.comando in ("reabrir", "liberar-fonte"):
            if len(siglas) != 1 or not a.responsavel or not a.justificativa:
                ap.error(f"{a.comando} exige exatamente uma --fonte, --responsavel e --justificativa")
            if a.comando == "liberar-fonte":
                resultado = aquisicao.liberar_fonte(a.dados, siglas[0], a.responsavel, a.justificativa)
            else:
                if not a.inicio or not a.fim:
                    ap.error("reabrir exige --inicio e --fim")
                resultado = aquisicao.reabrir(a.dados, siglas[0], a.inicio, a.fim, a.responsavel, a.justificativa)
            aquisicao.gravar(resultado, a.saida)
            return saida.SUCESSO
        if a.comando == "sonda":
            hashes = json.loads(open(a.hashes, encoding="utf-8").read()) if a.hashes else None
            relatorio = aquisicao.sonda(siglas[0], hashes, guardar_em=a.guardar)
            aquisicao.gravar(relatorio, a.saida)
            return 0 if relatorio["situacao"] == "DOWNLOAD_INTEGRO" else 4
        if a.comando == "cobertura":
            if not a.inicio:
                ap.error("cobertura exige --inicio")
            manifesto = aquisicao.cobertura(a.dados, siglas, a.inicio, a.fim or date.today())
            aquisicao.gravar(manifesto, a.saida)
            # 0 só sem lacunas conhecidas no escopo declarado; lacunas são pendência (3), não sucesso integral.
            return saida.SUCESSO if not manifesto["lacunas"] and not manifesto["sem_data_identificada"] else saida.CONCLUIDO_COM_PENDENCIAS
        if a.comando == "coletar-dia":
            if not a.data:
                ap.error("coletar-dia exige --data")
            inicio = fim = a.data
        else:
            if not a.inicio or not a.fim:
                ap.error("coletar-intervalo exige --inicio e --fim")
            inicio, fim = a.inicio, a.fim
        from ..coleta.coletor import IntervaloInvalido
        try:
            resumo = aquisicao.coletar(a.dados, siglas, inicio, fim, a.limite, a.dry_run, a.reverificar, a.contingencia,
                                       a.permitir_longo)
        except IntervaloInvalido as erro:
            ap.error(str(erro))
        aquisicao.gravar(resumo, a.saida)
        if resumo["fontes"] and all(aquisicao.fonte_bloqueada(p) for p in resumo["fontes"].values()):
            return 4
        return 3 if resumo["pendencias"] else 0
    if a.comando == "ouro":
        from . import ouro
        if not a.pdfs:
            ap.error("ouro exige --pdfs PASTA")
        resultado = ouro.executar(a.pdfs, a.manifesto or ouro.MANIFESTO_PADRAO)
        if a.saida:
            with open(a.saida, "w", encoding="utf-8") as destino:
                json.dump(resultado, destino, ensure_ascii=False, indent=2)
        print(json.dumps({"resumo": resultado["resumo"], "edicoes": [{k: e.get(k) for k in ("data", "situacao", "divergencias", "desempenho")}
                                                                     for e in resultado["edicoes"]]}, ensure_ascii=False, indent=2))
        return ouro.codigo_de_saida(resultado)
    if a.comando == "validar-real":
        from . import validacao_real
        if not a.origem or not a.data:
            ap.error("validar-real exige ARQUIVO.pdf e --data")
        if not Path(a.origem).is_file():
            print(json.dumps({"resultado": "ARQUIVO_AUSENTE", "codigo_de_saida": saida.NAO_EXECUTADO,
                              "arquivo": Path(a.origem).name}, ensure_ascii=False, indent=2))
            return saida.NAO_EXECUTADO
        resumo = validacao_real.executar(a.origem, a.data, a.url, a.dados, a.amostra)
        if a.saida:
            with open(a.saida, "w", encoding="utf-8") as destino:
                json.dump(resumo, destino, ensure_ascii=False, indent=2)
        print(json.dumps({k: v for k, v in resumo.items() if k != "fluxo"}, ensure_ascii=False, indent=2))
        return resumo["codigo_de_saida"]
    if a.comando == "demonstracao":
        from . import demonstracao
        print(json.dumps(demonstracao.criar(a.dados), ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "prova-coleta":
        from . import prova
        rel = prova.executar(a.dados, fonte=(a.fonte or ["auniao"])[0], data=a.data)
        prova.gravar(rel, a.saida)
        return rel["codigo_de_saida"]
    if a.comando in ("rotina-diaria", "agendar-windows"):
        from . import rotina
        if a.comando == "rotina-diaria":
            try:
                r = rotina.executar(a.dados, fontes=tuple(a.fonte or ("auniao",)))
            except rotina.RotinaEmAndamento as erro:
                print(json.dumps({"resultado": "EM_ANDAMENTO", "erro": str(erro)}, ensure_ascii=False))
                return saida.NAO_EXECUTADO
            print(json.dumps(r, ensure_ascii=False, indent=2))
            return r["codigo_de_saida"]
        from pathlib import Path as _Path
        dados_resolvido = _Path(a.dados).resolve()
        script = dados_resolvido / "gediv-rotina.cmd"
        conteudo = rotina.script_windows(dados_resolvido)
        acao = rotina.acao_oculta_windows(dados_resolvido)
        plano = rotina.plano_agendamento_windows(dados_resolvido)
        comandos = [item["comando"] for item in plano]
        if a.aplicar:
            import os as _os
            import subprocess
            if _os.name != "nt":
                print(json.dumps({"resultado": "RECUSADO", "erro": "--aplicar só funciona no Windows"}, ensure_ascii=False))
                return saida.USO_INCORRETO
            (script.parent / "rotina").mkdir(parents=True, exist_ok=True)
            script.write_text(conteudo, encoding="utf-8", newline="")
            for item in plano:
                _Path(item["xml_arquivo"]).write_text(item["xml"], encoding="utf-16")
                if subprocess.run(item["comando"]).returncode != 0:
                    print(json.dumps({"resultado": "FALHA_AO_CRIAR_TAREFA", "tarefa": item["tarefa"],
                                      "orientacao": "Se apareceu 'Acesso negado': abra o PowerShell com o botão direito > "
                                                    "'Executar como administrador' e rode o comando de novo."},
                                     ensure_ascii=False, indent=2))
                    return saida.FALHA
        print(json.dumps({
            "resultado": "TAREFAS_CRIADAS" if a.aplicar else "SIMULACAO",
            "acao_sem_janela": acao,
            "script_manual": str(script),
            "tarefas": [{"tarefa": i["tarefa"], "gatilho": i["gatilho"], "xml_arquivo": i["xml_arquivo"]} for i in plano],
            "comandos": comandos,
        }, ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando in ("backup", "verificar-backup", "restaurar"):
        import os as _os
        from . import backup
        try:
            if a.comando == "backup":
                if a.estimar:
                    r = backup.estimar_tamanhos(a.dados)
                else:
                    destino_bak = a.saida or "backups"
                    incluir_acervo = not a.leve or a.completo
                    r = backup.gerar(a.dados, destino_bak, incluir_acervo=incluir_acervo)
                    drive_dir = (a.drive_dir or _os.environ.get("GEDIV_BACKUP_DRIVE_DIR") or "").strip()
                    if drive_dir:
                        r["drive"] = backup.copiar_para_drive(r["arquivo"], drive_dir)
                    if a.retencao:
                        r["retencao_local"] = backup.aplicar_retencao(
                            destino_bak, diarios=14, semanais=4, simular=a.simular, verificar_ultimo=True
                        )
                        if drive_dir:
                            r["retencao_drive"] = backup.aplicar_retencao(
                                drive_dir, diarios=14, semanais=4, simular=a.simular, verificar_ultimo=True
                            )
            elif a.comando == "verificar-backup":
                r = backup.verificar(a.arquivo or a.pasta or "backups")
            else:
                if not a.arquivo or not a.destino:
                    print(json.dumps({"resultado": "USO", "erro": "informe --arquivo e --destino"}, ensure_ascii=False))
                    return saida.USO_INCORRETO
                r = backup.restaurar(a.arquivo, a.destino)
        except backup.ErroBackup as erro:
            print(json.dumps({"resultado": "FALHA", "erro": str(erro), "codigo_de_saida": saida.FALHA}, ensure_ascii=False))
            return saida.FALHA
        r["codigo_de_saida"] = saida.SUCESSO
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando in ("gerar-candidato-snapshot", "promover-snapshot-publico", "revogar-snapshot-publico"):
        from . import snapshot
        try:
            if a.comando == "gerar-candidato-snapshot":
                r = snapshot.gerar_candidato(a.dados)
            elif a.comando == "promover-snapshot-publico":
                r = snapshot.promover(a.dados, a.responsavel, a.justificativa, gerar_agora=a.gerar)
            else:
                r = snapshot.revogar(a.dados, a.responsavel, a.justificativa)
        except FileNotFoundError:
            print(json.dumps({"resultado": "BANCO_AUSENTE", "codigo_de_saida": saida.NAO_EXECUTADO}, ensure_ascii=False))
            return saida.NAO_EXECUTADO
        except ValueError as erro:
            print(json.dumps({"resultado": "RECUSADO", "erro": str(erro), "codigo_de_saida": saida.FALHA}, ensure_ascii=False))
            return saida.FALHA
        r["codigo_de_saida"] = saida.SUCESSO
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return saida.SUCESSO
    if a.comando == "publicar-snapshot-publico":
        from ..nucleo.banco import Banco
        from ..painel import indicadores

        pasta_dados = Path(a.dados)
        caminho_banco = pasta_dados / "observatorio.sqlite3"
        if not caminho_banco.is_file():
            print(json.dumps({
                "resultado": "BANCO_AUSENTE",
                "codigo_de_saida": saida.NAO_EXECUTADO,
                "dados": str(pasta_dados),
            }, ensure_ascii=False, indent=2))
            return saida.NAO_EXECUTADO
        destino = Path(a.saida) if a.saida else pasta_dados / indicadores.ARQUIVO_SNAPSHOT_PUBLICO
        banco = Banco(caminho_banco)
        try:
            snap = indicadores.publicar_snapshot_publico(banco, destino)
        except ValueError as erro:
            print(json.dumps({
                "resultado": "SNAPSHOT_INVALIDO",
                "erro": str(erro),
                "codigo_de_saida": saida.FALHA,
            }, ensure_ascii=False, indent=2))
            return saida.FALHA
        finally:
            banco.fechar()
        painel_pub = snap.get("painel") or {}
        print(json.dumps({
            "resultado": "OK",
            "arquivo": str(destino),
            "gerado_em": snap.get("gerado_em"),
            "indicadores": painel_pub.get("indicadores"),
            "resumo_nivel_vertical": (painel_pub.get("series") or {}).get("resumo_nivel_vertical"),
            "codigo_de_saida": saida.SUCESSO,
        }, ensure_ascii=False, indent=2))
        return saida.SUCESSO
    resumo = fluxo.executar(a.dados, a.origem, a.data, a.url, a.refazer_pendentes)
    print(json.dumps(resumo, ensure_ascii=False, indent=2))
    return resumo["resultado"]["codigo"]


if __name__ == "__main__":
    sys.exit(main())
