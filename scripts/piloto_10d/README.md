# PILOTO-10D — como instalar e rodar

Pacote PRIVADO: `prova-foto.json` e `conferencia-dot.csv` têm nomes, matrículas e processos publicados no Diário. Não suba esses arquivos ao GitHub (já estão no `.gitignore`).

## O que é preciso
- Linux com Python 3 (testado no 3.13), Tesseract 5 com o idioma português (`tesseract-ocr`, `tesseract-ocr-por`) e Poppler (`poppler-utils`).
- Os oito PDFs do Diário listados em `edicoes.json` (não vão no pacote; são conferidos pelo SHA-256).

## Instalação
```bash
python3 -m venv venv
venv/bin/pip install -r scripts/piloto_10d/requirements.txt
venv/bin/playwright install chromium      # só para o teste de tela
```

Se algum pacote não existir no seu ambiente, instale um por um: `for p in pdfplumber pytesseract pypdf openpyxl pillow; do venv/bin/pip install "$p"; done`. Esses cinco bastam com `--sem-navegador --sem-suite`.
Antes de começar, o comando confere tudo e lista o que falta (código 3).

## Comando único
```bash
venv/bin/python scripts/piloto_10d/provar.py --acervo <pasta dos PDFs> --saida <pasta nova e vazia>
```
Termina com código 0 só se tudo passar; qualquer falha dá código 1. Leva cerca de 20 minutos em 2 núcleos.
`--sem-navegador` e `--sem-suite` pulam essas partes, e o resultado registra que elas não foram executadas.

## Saída (privada)
`resultado.json` (esperado × observado de cada controle), `excel-csv/` (Excel mestre e CSVs), `painel/` (painel.csv, 49 chaves), `tela/` (telas), `replica/` (painel de teste com a foto de cada ato), `logs/`.

## Como voltar atrás
Nada foi publicado nem alterado na automação. Para desfazer, basta não usar este pacote. No código, a versão anterior a este trabalho é o commit `6338852` da cópia privada.

## Limites
- Não é o pacote perdido do piloto nem a R06 545d203: é uma nova implementação dos critérios sobre o código atual.
- A versão do leitor (`VERSAO`) NÃO foi aumentada: aumentar faz a automação reler todos os Diários. Isso é decisão da responsável, no ensaio.
- Prova pela foto: transcrição visual feita pelo Claude, uma leitura só. A Dot conferiu 47 linhas por conta própria (`conferencia-dot.csv`); o resto espera a auditoria dela.
