# Lupa da leitura (03/12/2026)

Pedido da responsável: o robô se confere sozinho, sem revisão humana. A lupa aprende a anatomia da resenha e só
aceita uma decisão quando tudo fecha.

## O que a lupa confere
- **Hierarquia:** Secretaria de Estado da Administração > DEREH > GEDIV (Gerência Executiva de Concessão de Direitos e
  Vantagens) > Resenha nº/ano > expediente > tabela > carimbo (PUBLIQUE-SE / REPUBLICADO). Variantes da GEDIV lidas no
  Diário: "CONC.", "CONCESSÃO", sem o "E", palavras embaralhadas pela leitura e a sigla.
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
- **Lei:** se a resenha de progressão cita lei, uma delas tem de estar em `observatorio/leitura/leis_gediv.json`
  (18 leis lidas no próprio Diário, com ano e eixo) e ser anterior à resenha.
- **Republicação:** só com o carimbo de republicação + mesma resenha + mesmo processo. Mesmo servidor com outro processo,
  meses depois, é decisão nova. As 97 republicações do banco de teste seguem essa regra.

## Regra de confirmação com a lupa
Lupa sem falha **e** processo, matrícula e nome achados por pelo menos um leitor da camada de texto **e** um da imagem
(duas famílias independentes; se o texto da página foi declarado inválido, os dois OCR têm de concordar) **e** nenhuma
regra do classificador contra **e** a trava do nº da resenha (D-45).

Comando (só leitura, só contagens): `python -m observatorio.operacao lupa-leitura --dados PASTA`

## Medição no banco de teste (staging, 3.716 decisões vigentes, antes da trava D-45)
- Regra de hoje: 1.326 confirmadas. Com a lupa: 2.527.
- 12 que hoje passariam e a lupa segura (dígito perdido no processo, total de dias que não bate, cargo desconhecido).
- A trava D-45 precisa do texto das páginas, que não está no banco de teste: o número final sai no PC
  (`MEDIR-LUPA.bat`).
