# Licenças dos programas de terceiros

Conferido em 25 e 26/12/2026, na licença publicada por cada projeto ou no registro do pacote instalado. É leitura técnica, não parecer jurídico: antes de publicar, vale a conferência do setor jurídico.

**Regra:** só entra peça gratuita, com licença que permita o uso por órgão público e que não obrigue mais do que citar o autor e guardar o texto da licença. Projeto sem licença não é copiado: serve só de estudo.

Essas peças são instaladas na hora, da fonte oficial, nas versões escritas em `versoes-testadas.txt`. **Só uma vem dentro deste pacote, desde a C32:** o modelo de letras latinas do segundo leitor (`observatorio/leitura/modelos/`), sem nenhuma alteração, com o texto da licença e o aviso de autoria ao lado, como a Apache-2.0 pede. Quem passar a guardar cópia de outra peça aqui precisa fazer o mesmo.

## O que informar no lançamento

1. Uma página "Créditos e licenças" com esta lista: nome da peça, de quem é e a licença.
2. O repositório privado não dispensa o cuidado: sempre que o programa for entregue ou copiado para outro lugar com essas peças dentro, vão junto o texto das licenças e os avisos de autoria.
3. Nenhuma peça em uso pede pagamento, cadastro ou pedido de autorização.
4. O código feito para o Observatório continua sendo do projeto. A licença dele é decisão da responsável, com o jurídico.

## Em uso

| Peça | De quem é | Para que serve | Licença | O que fazer |
|---|---|---|---|---|
| pdfplumber | Jeremy Singer-Vine | Ler texto e tabela do PDF | MIT | Citar |
| pypdf | Mathieu Fenniak e colaboradores | Abrir o PDF | BSD-3-Clause | Citar |
| pypdfium2 | pypdfium2-team (usa o PDFium) | Transformar a página em imagem | BSD-3-Clause e Apache-2.0 | Citar |
| pillow | Secret Labs AB e colaboradores do Pillow | Tratar imagem | MIT-CMU | Citar |
| numpy | NumPy Developers | Contas com imagem | BSD-3-Clause e outras livres | Citar |
| pytesseract | Samuel Hoffstaetter | Chamar o Tesseract | Apache-2.0 | Citar |
| Tesseract e o português dele | Hewlett Packard Company e Google Inc. | Primeiro leitor de imagem | Apache-2.0 | Citar |
| rapidocr | RapidOCR Authors | Segundo leitor de imagem | Apache-2.0 (RapidOCR Authors) | Citar |
| Modelos PP-OCRv5 e PP-OCRv6 | Baidu, projeto PaddleOCR | O que o RapidOCR usa para ler | Apache-2.0 (Baidu, projeto PaddleOCR) | Citar o RapidOCR e o PaddleOCR |
| onnxruntime | Microsoft Corporation | Rodar os modelos sem placa de vídeo | MIT | Citar |
| opencv-python-headless | Olli-Pekka Heinisuo (pacote) e OpenCV | Achar as linhas da tabela | Apache-2.0 | Citar |
| cryptography | Colaboradores do cryptography | Proteger a cópia de segurança | Apache-2.0 ou BSD-3-Clause | Citar |
| Poppler (pdftotext) | Projeto Poppler | Segunda leitura do texto | GPL | Só é chamado como programa separado, do sistema. Não copiar para dentro do pacote |

### Entram junto na instalação

Peças que as de cima usam por dentro. Licença lida em cada pacote instalado em 26/12/2026.

| Peça | De quem é | Licença |
|---|---|---|
| pdfminer.six | Yusuke Shinyama, Pieter Marsman | MIT |
| charset-normalizer | Ahmed R. Tahri | MIT |
| cffi | Armin Rigo, Maciej Fijalkowski | MIT-0 |
| pycparser | Eli Bendersky | BSD-3-Clause |
| omegaconf | Omry Yadan | BSD |
| pyyaml | Kirill Simonov | MIT |
| shapely | Sean Gillies | BSD-3-Clause |
| pyclipper | Angus Johnson, Maxime Chalton, Lukas Treyer, Gregor Ratajc | MIT |
| flatbuffers | Derek Bailey | Apache-2.0 |
| protobuf | Google (protobuf) | BSD-3-Clause |
| packaging | Donald Stufft | Apache-2.0 ou BSD-2-Clause |
| requests | Kenneth Reitz | Apache-2.0 |
| urllib3 | Andrey Petrov | MIT |
| idna | Kim Davies | BSD-3-Clause |
| certifi | Kenneth Reitz | MPL-2.0 |
| tqdm | tqdm developers | MPL-2.0 e MIT |
| colorlog | Sam Clements | MIT |
| six | Benjamin Peterson | MIT |

A MPL-2.0 (certifi e tqdm) só obriga a mostrar as mudanças feitas nos arquivos da própria peça. Aqui elas são usadas como vêm, sem mudança: basta citar.

## Só para testes

| Peça | Licença |
|---|---|
| openpyxl | MIT |
| reportlab | BSD |
| fonttools | MIT |
| jsdom | MIT |
| playwright | Apache-2.0 |

## Opcional, desligado (extra `paddleocr`)

paddleocr, paddlex e paddlepaddle (Apache-2.0) e psutil (BSD-3-Clause). O PyMuPDF saiu em 25/12/2026: a licença dele é AGPL ou paga, e a AGPL obriga a abrir o código de quem oferece o serviço pela rede. No lugar entrou o pypdfium2.

## Estudados

| Projeto | Licença | Decisão |
|---|---|---|
| PaddleOCR-VL 1.8 (modelo de IA; de PaddlePaddle, da Baidu) | Apache-2.0 | Pode usar, citando. Em teste. A página oficial diz Apache-2.0, mas o arquivo da licença desta versão ainda não está lá (nas versões 1.0 e 1.6 está): conferir de novo antes de usar fora do teste |
| Qwen3-VL 2B (modelo de IA; da equipe Qwen, da Alibaba) | Apache-2.0 | Pode usar, citando. Em teste |
| llama.cpp (programa que roda as duas IAs; The ggml authors) | MIT | Pode usar, citando. Em teste |
| Surya | Código Apache-2.0; modelo OpenRAIL-M modificada, com limite de US$ 5 milhões de receita ou recursos | NÃO usar: não é claro para órgão público |
| olmOCR | Apache-2.0 | NÃO cabe: exige placa de vídeo com 12 GB |
| Gemini, plano gratuito | Termos do Google | NÃO usar: o Google proíbe enviar dado pessoal no plano gratuito e usa o conteúdo para melhorar os produtos dele |
| survos/ocr-correct | MIT | Pode usar, citando. Só estudado |
| ourgoaindata/bakasur e pedro0102-hyand/SigaLei | Sem licença publicada | Só estudo. Nenhuma linha foi copiada |
