# Lupa da leitura (03/12/2026)

Pedido da responsável: o robô se confere sozinho, sem revisão humana. A lupa aprende a anatomia da resenha e só
aceita uma decisão quando tudo fecha.

## O que a lupa confere
- **Hierarquia:** Secretaria de Estado da Administração (SEAD) > DEREH (Diretoria Executiva de Recursos Humanos) > GEDIV
  (Gerência Executiva de Concessão de Direitos e Vantagens) > Resenha nº/ano > expediente > tabela > carimbo
  (PUBLIQUE-SE / REPUBLICADO). Sem vínculo pelo GS (atos apenas com GS, sem DEREH e sem GEDIV, ficam fora). Variantes
  da GEDIV lidas no Diário: "GERÊNCIA", "GEREN.", "GEREN", "GER.", "GER", "EXECUTIVA", "EXEC.", "EXEC", "CONCESSÃO",
  "CONCESS.", "CONCESS", "CONC.", "CONC", "DIREITOS E VANTAGENS" ou sem o "E", palavras embaralhadas pela leitura e a sigla.
- **Abono de Permanência** pode vir só com o cabeçalho da DEREH: o dado é da GEDIV (Tempo de Serviço).
- **Vacância** é dado da DEREH e não entra (39 resenhas no banco de teste, todas fora; nenhuma contada).
- **Colunas por modelo:** Progressão vertical e horizontal (classes A–J, níveis I–XII, "NÍVEL 2 NÍVEL 3" da Polícia
  Civil), TS-01 (dias por origem), TS-02 (origem do tempo, período, total de dias), TS-03/04, TS-05, TS-06, Abono SEAD e
  Abono FUNDAC (colunas em outra ordem).
- **Formatos:** processo (`SAD-PSE-2026/12345`, ano até o da publicação), matrícula (6 a 8 posições), nome só com letras.
- **Matemática:** no TS-02 o total de dias tem de bater com o período (com o primeiro e o último dia); datas válidas e em
  ordem; nível/classe de destino depois do de origem; zero lido como letra "o" é consertado.
- **Mesma linha:** processo e matrícula têm de estar na mesma linha da tabela.
- **Cargo:** separado do nome com vocabulário dos cargos publicados; conserta a letra comida pelo recorte
  ("ROFESSO DUCACAO ASS" → PROFESSOR DE EDUCACAO BASICA). Cargo desconhecido retém a decisão (não inventa).
- **Republicação:** só com o carimbo de republicação + mesma resenha + mesmo processo. Mesmo servidor com outro processo,
  meses depois, é decisão nova. As 97 republicações do banco de teste seguem essa regra.

## Segundo leitor de imagem (PaddleOCR leve)
`observatorio/operacao/segundo_leitor.py`: o motor de OCR do PaddleOCR na versão leve (`rapidocr_onnxruntime`,
Apache-2.0, modelos dentro do pacote, sem internet na hora de ler). É outro motor, diferente do Tesseract. Lê só as
decisões que a lupa segura por falta de concordância e as que ela confirmaria em página lida por OCR (ali o leitor
principal e o `ocr` são o mesmo Tesseract e podem errar o mesmo dígito). Confere a **mesma linha**: processo e
matrícula na mesma faixa da página, nome nela ou na vizinha. Banco principal só leitura; o voto (sim/não por campo,
sem texto) vai para `dados/conferencia/segundo-leitor.sqlite3`.

## Regra de confirmação com a lupa
Lupa sem falha **e**, para processo, matrícula e nome:
- camada de texto funcionando na linha: um leitor da camada de texto **e** um da imagem a favor;
- texto da página ausente ou declarado inválido: dois leitores da imagem a favor;
- camada de texto presente mas sem achar nada da linha: Tesseract **e** o segundo motor a favor;
- o segundo motor leu e não achou na mesma linha: retida.

E ainda: nenhuma regra do classificador contra **e** a trava do nº da resenha (D-45).

Comandos (banco só leitura): `python -m observatorio.operacao segundo-leitor --dados PASTA` e
`python -m observatorio.operacao lupa-leitura --dados PASTA` (só contagens). No PC: `LUPA-SEGUNDO-LEITOR.bat`.

## Gabarito da amostra (30 decisões conferidas no Diário, 01/12)
Sem o segundo leitor e antes da trava D-45: barra 2 dos 5 erros (nome grudado, cargo grudado) e passa 24 dos 25
certos. Os outros 3 erros: processo com dígito trocado em página de OCR (o segundo leitor confere a linha) e duas
linhas da resenha 214 que são da 204 (a trava D-45 foi feita para esse caso; roda só com o texto das páginas, no PC).

## Medição no banco de teste (staging, 3.716 decisões vigentes, antes da trava D-45)
- Regra de hoje: 1.326 confirmadas. Com a lupa: 2.527.
- 12 que hoje passariam e a lupa segura (dígito perdido no processo, total de dias que não bate, cargo desconhecido).
- A trava D-45 precisa do texto das páginas, que não está no banco de teste: o número final sai no PC
  (`MEDIR-LUPA.bat`).

## Gabarito da conferência dela (aba "corrigida", 237 linhas conferidas no PDF, 03/12)
Padrões ajustados: letras do cargo espaçadas pelo OCR ("T E C N IC O"), conectivo do nome levado para o cargo
("FERREIRA DE ⏎ PONTES"), carimbo "Publicado no D.O.E." lido como continuação do nome, só a classe de destino legível,
cargos ECONOMISTA e PROFESSOR DE ORQUESTRA, ofício coletivo (um processo -OFI- para várias pessoas da mesma resenha) e
nome colado ("IGORWESLLEY"): a lupa só propõe a separação; quem decide é o segundo motor de OCR (nomes reais como
JOSEMARY também parecem colados). Sem o segundo motor, o nome suspeito fica retido.

Na cópia de teste estão 63 dos 82 erros e 153 dos 155 certos (as outras linhas mudaram de identificação depois da
releitura). Resultado: 63 de 63 erros barrados (42) ou corrigidos pela lupa (21); 142 de 153 certos passam (os 11
retidos são de leitores que não concordam; o segundo motor pode liberá-los no PC). Os valores corrigidos só chegam ao
painel quando a exportação usar a leitura da lupa (integração com o ramo staging, a decidir).
