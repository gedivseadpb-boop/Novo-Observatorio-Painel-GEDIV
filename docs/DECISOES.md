# Registro de decisões técnicas

Formato curto: contexto → decisão → consequência. Decisões novas entram no topo.

## D-57 · Painel sem "não informado" nem "outros"; correção pela planilha do painel (04/12/2026)
- **Regra permanente (palavras dela, 04/12/2026 00:23):** "eu não quero outros gráficos na planilha do dashboard com informações assim, não informado. Outros. [...] isso não existe. Se isso for para existir futuramente, a gente vai fazer um painel [...] de observação para correção dos diários. Mas isso quando a gente já verificar tudo."
- **Decisão:** decisão sem classificação completa não vai ao painel, nem com SIM dela: progressão sem grupo da lista oficial ou sem Vertical/Horizontal; tempo de serviço sem tipo da lista oficial; resultado que não seja Deferido ou Indeferido; progressão deferida sem classe (A–F) ou nível (I–X) lidos (`checagem_painel.falta_classificacao`, aplicada em `concordancia.confirmadas`). Ela fica na aba Entrada com o motivo e volta sozinha quando a leitura achar o campo ou quando ela corrigir na planilha. Classe igual e salto de nível continuam podendo ser liberados pelo SIM dela (são regra, não falta de dado).
- **Planilha do painel:** nenhum "não informado", "não lido", "(não se aplica)" ou grupo "Não informado no Diário". Campo que o Diário não traz (grupo e classe no tempo de serviço) fica vazio e não vira categoria nos Totais.
- **Correção pela planilha (palavras dela, 03/12/2026 23:56):** "Eu quero conferir depois e poder mudar o dado." O que ela muda na aba Publicada vira correção guardada (`correcao_painel`), aplicada à base em toda leitura e respeitada pelo gabarito.
- **Pendente na tela do painel (sem mexer em cabeçalho nem cores):** tirar a opção de resultado "Outro", a legenda e a aba escondidas "Outros benefícios", a linha "Grupo não informado" com zero e a nota "Outros termos em análise". Só quando ela liberar a publicação. O painel de observação para correção dos diários não é feito agora.
- **Publicação:** continua desligada (`PUBLICAR_PAINEL = "0"`). Palavras dela, 04/12/2026 00:17: "vamos refinar [...] Vamos subir certo, porque eu não quero estar apagando incêndio."

## D-56 · Painel retido; porta de entrada com checagem pelas listas oficiais (03/12/2026)
- **Ordem da responsável:** o painel novo fica retido até ela ver e corrigir a planilha com os números que vão para o dashboard. A nuvem continua lendo o Diário e atualizando a base, mas não envia nada ao painel (`PUBLICAR_PAINEL = "0"` em `nuvem/producao/rodar.py`). O painel no ar não muda.
- **Proposta aceita por ela:** uma planilha só, "PAINEL - dados publicados GEDIV" (privada, no Drive dela), com as abas Publicada, Entrada, Conferir por ato, Totais, Listas oficiais e Leia-me, colunas em português e valores só das listas oficiais. Só a linha que passa na checagem (`observatorio/operacao/checagem_painel.py`) pode ir ao painel; a que não passa fica na Entrada com o motivo, sem travar as outras. SIM dela na conferência vale mais que a checagem.
- **Regra dos níveis (palavras dela):** "Os níveis só vão de 1 para 2 na progressão horizontal. Na vertical, a pessoa pode estar no A e ir para qualquer outro [...] do A para o B, do A para o C, do C para o B." Só o GAJ tem regra diferente. Vertical: qualquer classe A–F para outra diferente vale. Horizontal: sobe 1 nível por vez (fora do GAJ); salto ou volta fica fora até SIM dela.
- **Busca no Diário (palavras dela):** "Você busca sempre, sempre pela seção mãe, SEAD, e lá dentro tem GDIV, ou Gerência Executiva de Concessão de Direitos e Vantagens, ou algum nome parecido." O leitor já limita cada ato à seção da GEDIV dentro da SEAD (o ato termina no cabeçalho de outra unidade ou de outra secretaria) e reconhece o nome abreviado e partido pelo OCR. Ele ainda lê a edição inteira; começar pela seção SEAD só ganharia tempo e não muda o resultado.
- **Ato cortado entre páginas (palavras dela):** "a página ela pode vir cortada, sendo iniciada na página 3 e finalizada na página 2." O leitor já junta a continuação na página SEGUINTE (cabeçalho repetido ou "continua") e marca para conferência o ato sem término reconhecido. A continuação em página ANTERIOR ainda não é juntada: pendente.
- **Consequência:** `painel-observatorio.csv` ganha `nivelDe`/`nivelPara` (nível da horizontal, que já estava na base mas não aparecia).

## D-52 · Ataque às retidas sem afrouxar a trava (03/12/2026)
- **Pedido da responsável:** "Sim, ataque as retidas", mantendo o erro zero.
- **Segunda leitura de OCR:** o `ocr_psm6` (página inteira como um bloco só) misturava as duas colunas do Diário e devolvia a página pela metade. Foi trocado pelo `ocr_psm4` (Tesseract, "uma coluna de tamanhos variáveis"), que leu certo todas as linhas da amostra em que o psm 6 falhou. Ele vota nos 3 campos (nome, matrícula e processo).
- **Resenha:** a trava D-45 barrava toda página de OCR com resenhas fora de ordem crescente, mas o Diário não numera em ordem (pág. 3 de 01/05/2026: 232 e 175 à esquerda, 204 e 214 à direita). Agora a linha sai da trava só se a IMAGEM (OCR padrão), a CAMADA DE TEXTO (pypdf e pdfium) e o leitor principal acharem o processo e o puserem na mesma resenha gravada. Uma discordância mantém a linha fora. Página só de imagem continua na regra antiga.
- **Conferência humana vence:** linha com "Não" na amostra conferida (ou em qualquer planilha de conferência em `dados/revisao`) nunca entra pelo consenso.
- **Resultado na cópia da nuvem (224 diários):** confirmadas de 897 para 1.849, sem nenhuma linha errada da amostra no painel. As 5 linhas com "Não" ficam fora pelas próprias travas.
- **Consequência:** versão da conferência 1.1; a primeira conferência no PC depois disso relê todas as decisões.

## D-50 · Painel só dos 2 eixos, sem "Modalidade pendente" (03/12/2026)

Pedido da responsável: "É só o dashboard desses eixos." Leis, portarias, atos normativos, republicações por incorreção e a aba
Outros benefícios já não chegavam à tela (D-46/D-48). O que ainda aparecia fora do padrão era a fatia "Modalidade pendente":
progressões em que a leitura não identificou se é Vertical ou Horizontal. Elas saem do painel e da exportação para o site
(`preliminar.fora_do_painel`) e voltam sozinhas quando a leitura identificar a modalidade. Nada é apagado do banco.
No banco de teste (staging) eram 16 decisões, todas da resenha 193/2026 (Técnico Administrativo).

## D-49 · Resenhas de mesmo número em edições ou eixos diferentes não se anulam (03/12/2026)
- **Contexto:** a chave do ato lógico era só gerência + tipo + número + órgão + natureza. Resenhas diferentes com o mesmo número (ex.: R434/2026 de Progressão em 11/08 e a de Tempo de Serviço) viravam "versões" uma da outra e as decisões de uma saíam do painel. E a mesma resenha lida com o órgão de jeitos diferentes (R175/2026 com e sem "DEREHG-SSEAD") virava duas e contava em dobro.
- **Decisão (com o "sim" da responsável):** dentro da família de mesmo número, duas representações só são o mesmo ato se forem do mesmo eixo e tiverem pelo menos um processo em comum, ou forem da mesma data com o mesmo órgão (ou um deles sem órgão lido). Cada grupo ganha sua chave (com data e eixo quando o número se repete). A passada roda a cada `executar` e é idempotente.
- **Resultado no banco de teste:** 103 decisões voltaram (Progressão 33 líquidas, Abono 41, outros Tempo de Serviço 15), 14 contadas em dobro saíram, 0 contadas em dobro entre atos; as 310 que continuam fora são cópias com o mesmo processo e eixo. As que voltaram ainda passam pela votação dos leitores antes de ir ao site (erro 0).

## D-48 · Painel só com 2 eixos, Abono dentro do Tempo de Serviço e filtro inteligente (03/12/2026)
- **Pedido da responsável:** "tirar alguns itens da busca, como atos, normas, por enquanto, depois a gente vai ter uma outra aba para isso." "Deixar claro que deve incluir abono de permanência dentro do tempo de serviço." "eu quero um cruzamento de dado transversal com um filtro inteligente que consiga fazer mostrar todos os dados que minha gerente queira." Regra máxima: "não mexa no cabeçalho e nem nas paletas de cores."
- **Só 2 eixos no painel:** só Progressão Funcional e Tempo de Serviço chegam ao painel. O eixo "outros" (atos, normas, portarias comuns, republicações etc.) some da busca, da lista, dos cartões, dos gráficos, das opções de filtro, das exportações e dos detalhes. Nada é apagado do banco nem da coleta. Controle único: `EIXOS_NO_PAINEL` em `observatorio/painel/adaptador.py` (servidor, exportação e página gerada leem essa constante).
- **Abono de Permanência:** é sempre Tempo de Serviço (eixo "tempo", subcategoria ABONO_PERMANENCIA), inclusive quando foi lido fora das tabelas (portaria). Esse abono continua "em conferência" (pendente): não entra no escopo confirmado nem nos totais de decisões confirmadas, e a revisão de decisão não aceita esse registro. Se o mesmo processo já tem decisão de Abono, ele não aparece duas vezes. A trava de erro 0 e as confirmações não mudaram.
- **Filtro inteligente:** botão "Filtro inteligente" ao lado do "Desfazer". Campos: período, texto livre, eixo, modalidade, nível/classe, serviço do Tempo de Serviço (TS-01 a TS-07, Abono, sem subcategoria), grupo, órgão/lotação, resultado, situação, servidor, matrícula e processo. No mesmo campo vale qualquer opção marcada (OU); entre campos, valem todos juntos (E). Cada opção mostra quantas decisões ficam ao marcá-la; opções com 0 ficam apagadas ou escondidas. Etiquetas removíveis, "Limpar tudo" e "Desfazer". Cartões, gráficos, lista e exportação seguem o mesmo recorte (`dashboardModel` + `buildServerExportUrl` / `/api/exportar`). Servidor, matrícula e processo só aparecem com login, como antes, e não vão para o endereço da página.
- **Como reativar "outros" (a futura aba):** em `adaptador.py`, trocar `EIXOS_NO_PAINEL = ("progressao", "tempo")` por `("progressao", "tempo", "outros")` e rodar `python scripts/construir_painel_unificado.py`. A aba, a opção do eixo e a legenda voltam sozinhas, e a exportação deixa de limitar os eixos. A nuvem e a prévia (`EIXOS_NO_AR`, D-46) têm sua própria constante e continuam só com os 2 eixos até nova decisão.
- **Cabeçalho e cores:** cabeçalho idêntico ao de antes (código e imagem, pixel a pixel) e nenhuma cor nova; conferido em `tests/test_filtro_inteligente_d48.py`.

## D-47 · Painel com login na Cloudflare, fora do GitHub (02/12/2026)
- **Pedido da responsável:** "eu queria um sistema simples de login, que eu crie o login e a senha através do PowerShell. Eu não quero nada de SSO, de recuperação de senha, de nada." Tirar o site do GitHub; sem hospedagem própria; "tudo tem que rodar só"; custo zero para sempre.
- **Como foi feito:** Cloudflare Pages (plano gratuito, sem cartão) com `_worker.js` e Workers KV. O painel aprovado (mesmo HTML e logo) só é servido com sessão válida; sem sessão aparece a tela de login. Senhas com PBKDF2-SHA256 (20.000 iterações) sobre HMAC com uma "pimenta" que fica só no PC dela e na Cloudflare. Sessão de 12 h; remover o usuário ou trocar a senha derruba a sessão na hora.
- **Comandos:** `python -m observatorio.nuvem configurar|implantar|enviar|usuario criar/remover/listar --dados C:\GEDIV\dados`.
- **Trava de publicação:** a rotina só envia dados depois do primeiro `enviar` manual, feito após o "pode publicar" dela. Depois disso, cada coleta (09h04 e 14h04) exporta e envia sozinha; se nada mudou, não envia (SHA-256).
- **Nome (02/12):** "Observatório de Dados da GEDIV", escolhido por ela; aparece no login e no título do painel na nuvem (só o texto muda).
- **Endereço e tela (02/12):** login em `paineldoepb.centralgestaopublica.com.br/login` (sem sessão, qualquer página leva ao /login); depois do login abre direto o painel completo, com o nome de quem entrou e "Sair" no lugar do botão "Acesso gerencial". Domínio ligado no Pages antes do CNAME no Registro.br.
- **Limite gratuito:** 100 mil acessos/dia e 1 mil gravações/dia no KV; acima disso dá erro, nunca cobrança.
- **Versão de teste (03/12):** pedido dela: "subir na branch staging e me mostrar o site". `python -m observatorio.nuvem staging` põe a tela completa, com a faixa "VERSÃO DE TESTE — não é o painel oficial", em `https://staging.observatorio-gediv-pb.pages.dev` (ramo `staging` = ambiente preview do Pages), com o mesmo login. O `_worker.js` só troca as chaves quando o endereço começa com `staging.` (`staging:*` em vez de `painel:*`, sempre com `X-Robots-Tag: noindex, nofollow`); no endereço oficial as respostas são as mesmas de antes (teste compara byte a byte com o programa anterior). O preview recebe o mesmo KV por `[[env.preview.kv_namespaces]]` no `wrangler.toml` e os segredos por `wrangler pages secret put --env preview` (uma vez, `staging_configurado`). Não muda as liberações do painel oficial nem é chamado pela rotina.

## D-46 · Primeira subida só com os 2 eixos (02/12/2026)
- **Decisão da responsável:** "para subir logo, não vamos usar ato normativo ou coisas de outras gerências, vacância, licença saúde. Tudo isso vai ser feito depois, em uma etapa seguinte. Então, não precisa excluir os dados [...] a partir de agora, qualquer publicação que não seja referente aos 2 eixos" fica fora.
- **Como foi feito:** `preliminar.exportar` só leva linhas dos eixos Progressão Funcional e Tempo de Serviço/Contribuição (`EIXOS_NO_AR`), e `preliminar.validar` recusa o pacote se aparecer outro. Nada é apagado do banco.

## D-45 · Trava do painel, regra 1.1: OCR psm6 não vota no nome e nº da resenha conferido na página (02/12/2026)
- **Pedido da responsável:** erro 0 e resolver, não só medir.
- **O que a medida mostrou (amostra CERTO, 30 linhas):** a trava deixava passar 1 linha com o nº da resenha errado (214/2026), numa página lida por texto+OCR com 4 resenhas fora de ordem. Só 31% das decisões confirmavam, porque o OCR "bloco único" (psm6) quase nunca acha o nome inteiro (falhou em ~2.100 casos). Tirar o psm6 de tudo soltaria um erro de processo (132/2026), então ele continua votando em processo e matrícula.
- **Regra 1.1 (`concordancia.confirmadas`):** (1) o psm6 não vota no nome; (2) a linha só vai ao painel se a última resenha citada antes do processo na página for a gravada (ou, em página de continuação, nenhuma outra aparecer antes) e, em página lida por OCR, se as resenhas da página aparecerem em ordem crescente (fora de ordem = colunas embaralhadas, como no caso 214/2026). O resto continua fora do painel. Nada é apagado do banco.
- **Limite honesto:** a amostra tem 30 linhas; erro 0 nela não prova erro 0 na base inteira. Cada nova amostra conferida pela GEDIV é medida com `medir-precisao` antes de publicar.

## D-44 · Primeira publicação do site: SEM nomes, de jan/2026 até a última edição lida (02/12/2026)
- **Escolha da responsável (opção 1):** o site sobe primeiro no formato já validado da D-16 (só números, gráficos e classificação; nome, matrícula, cargo e lotação vazios; processo trocado por código P-0001), agora com o período de 01/01/2026 até a última edição lida e **só com as decisões confirmadas por todas as leituras** (trava da D-42, aplicada por `exportar-painel`).
- **Nomes e parte da matrícula (D-37)** ficam para uma segunda publicação, depois de construído e testado o modo "com dados".
- **Como o arquivo chega:** o PC gera `preliminar.json` com `exportar-painel --inicio 2026-01-01`; ela o coloca na subpasta Planilhas do Drive do projeto; ele é conferido e copiado para `publicacao/preliminar.json`.
- **Publicação:** continua só por disparo manual do workflow "Painel no GitHub Pages" com `publicar`, depois de mostrar a ela exatamente o que vai ao ar e do "pode publicar" dela (D-36). Esta decisão não publica nada sozinha.
- **Amostra D-39:** 30 linhas conferidas, 5 com erro (16,7%), limite dela 0: as linhas de confiança ALTA não entram sozinhas; só entra o que as várias leituras confirmam.

## D-43 — Os 17 grupos do PCCR e matrícula não é pessoa (02/12/2026)

Respostas da responsável às perguntas K8 a K11 da planilha de pesquisa (aba Consulta reduzida).

1. **São 17 grupos com PCCR** (não 16 nem 22): Atividades Auxiliares (ATI-1300), Atividades de Nível Superior (ANS),
   Auditoria e Controle Interno (ACI), Companhia Estadual de Habitação (CEHAP), Divulgação e Promoção (DPS), Fiscalização
   Agropecuária (FAP), INTERPA (INT), Magistério (MAG), Orquestra Sinfônica da Paraíba (OSPB), Polícia Civil (GPC),
   Polícia Penal (GAJ), Políticas Públicas e Gestão Governamental (PPGG), Serviços de Informática (SEI), Serviços de
   Saúde (SSA), Servidores Civis da Área Tecnológica (SAT), Servidores Fiscais Tributários (SFT) e Técnicos
   Administrativos (AST).
2. **ESP** é o grupo especial de artes previsto na Constituição e **não tem PCCR**. O robô continua reconhecendo o ESP
   para o ato não sumir do painel, mas ele fica fora da lista dos 17 (`pccr=False` no catálogo).
3. **INT = Interpa**, com PCCR. O nome INTERPA passa a ser reconhecido.
4. **GAJ** aparece no Diário como "Grupo Ocupacional de Apoio Judiciário GAJ-1700"; a GEDIV chama o grupo de Polícia Penal.
5. **Saúde é SSA, sempre.** Nunca SAU.
6. **Matrícula não é pessoa.** Cada matrícula pertence a uma pessoa, mas uma pessoa pode ter mais de uma matrícula.
   - Decisões de matrículas diferentes nunca são tratadas como cópia uma da outra (a chave de duplicidade já é
     processo ou matrícula, nunca o nome).
   - O painel conta matrículas e pessoas separadamente: `servidores.matriculas`, `servidores.pessoas_pelo_nome`
     (aproximado: homônimos ficam juntos) e `servidores.nomes_com_mais_de_uma_matricula`.
   - A proteção de privacidade dos números públicos usa o menor entre matrículas e nomes distintos, para que várias
     matrículas da mesma pessoa não liberem um número que a identifique.
   - O cruzamento com o cadastro funcional só roda no ambiente restrito autorizado (PC), nunca na nuvem nem no Git.

A sigla da Companhia Estadual de Habitação é **CEHAP** (confirmada pela responsável em 02/12/2026).
Pendências: ATI e CEHAP ainda não têm resenha examinada (estado PROVISÓRIA). Os rótulos de grupo da tela aprovada
(`observatorio/web/unificado/index.html`) não foram alterados: mudar a tela exige o ok da responsável.
Versão das regras: `gediv-2026.12.02-1`.

## D-42 · Sem revisão humana manual: leitura múltipla com votação, reanálise automática e trava do painel (02/12/2026)
- **Decisão da responsável:** não haverá revisão manual ("não tem mais ninguém para fazer isso e eu não vou fazer"). A conferência é feita por várias leituras gratuitas, no computador dela, e "só o que continuar sem consenso" vai para ela, em último caso, com página e trecho marcados. Ela aprovou o fluxo e pediu para atualizar todas as regras.
- **Regra 1, leitura múltipla (`conferir-leituras`, módulo `concordancia`):** cada página com decisão é relida por leitores independentes do leitor principal (pdfplumber): `pypdf`, `pdfium` (motor de PDF do Chrome), `pdftotext` (Poppler, se instalado) e OCR Tesseract sobre a imagem da página (e uma 2ª segmentação de OCR em página que já era imagem). Processo, matrícula e nome precisam aparecer em TODAS as leituras que devolveram texto, com mínimo de 3 leituras. Nome colado, dígito trocado ou pedaço de outra coluna derrubam o voto.
- **Regra 2, estrutura:** mesmo com as leituras iguais, uma regra de consistência do CSV (ex.: nome contém lotação ou cargo, duplicidade, conflito, cruzamentos) deixa a decisão como `ALERTA`, que precisa da reanálise.
- **Regra 3, reanálise automática (`reanalisar`, módulo `reanalise`):** o que não ficou `CONFIRMADA` é relido de novo (OCR a 400 dpi, duas segmentações), comparado com a planilha interna `Base_BI` (se informada; divergência com ela nunca confirma) e, se configurado, lido por um assistente de IA que roda no computador (`GEDIV_IA_COMANDO`, por exemplo Claude Code em modo não interativo), 2 vezes, de forma independente. Só vira `CONFIRMADA_REANALISE` quando todas as fontes aplicáveis dão o mesmo valor que o robô extraiu. A IA não corrige dado sozinha: se ela ler outro valor, a decisão vira `CASO_DIFICIL`.
- **Regra 4, trava do painel:** a planilha e o JSON do painel (`exportar-painel`) só levam decisões `CONFIRMADA` ou `CONFIRMADA_REANALISE`. Sem conferência, o painel não publica nada. O número retido aparece no resumo (`retidas_sem_consenso`).
- **Regra 5, PDFs:** no modo sem acervo (`GEDIV_SEM_ACERVO=1`), o PDF só é apagado quando TODAS as decisões dele tiveram consenso. O que aguarda IA (`AGUARDA_IA`) ou é caso difícil mantém o PDF no computador.
- **Regra 6, casos difíceis:** ficam em `casos-dificeis/casos-dificeis-PRIVADO.csv`, só no computador (tem nome e matrícula): data, resenha, página, link oficial, campo em dúvida, leitores que discordaram e trecho marcado com « ». A rotina avisa com código 3 e o motivo.
- **O que isto garante e o que não garante:** garante que nada aparece no painel com leituras discordantes, nem contra a planilha interna. Não garante o caso em que todas as leituras e a planilha erram igual (ex.: erro impresso no próprio Diário), nem decisões que o robô não extraiu (omissões); estas são medidas pela cobertura contra a `Base_BI` (`conferir-planilha`).
- **Privacidade:** a tabela `consenso` e os resumos guardam só nomes de campos, de leitores e de regras, nunca valores lidos. A leitura por IA manda o texto da página (público, do Diário Oficial) ao assistente que ela já assina; fica desligada até ela configurar.

## D-41 · Planilha do painel no Drive e diários não guardados (02/12/2026)
- **Decisão da responsável:** a coleta fica no computador dela por enquanto; os diários não são armazenados; os dados vão para uma planilha que alimenta o painel.
- **Implementação:** passo `planilha_do_painel` da rotina (`exportar-painel`, com `GEDIV_PAINEL_DRIVE_DIR` apontando para a pasta sincronizada do Drive institucional) regrava `painel-observatorio.csv` e `preliminar.json` por troca atômica, sem duplicar; passo `descartar_pdfs` (`GEDIV_SEM_ACERVO=1`) apaga o PDF já lido, classificado e conferido, registrando o descarte (tabela `descarte`) para a reconciliação não baixar de novo e a cobertura continuar provada.

## D-40 · Vacância NÃO é da GEDIV (01/12/2026)
- **Decisão da responsável:** atos de **vacância** não pertencem à GEDIV e não entram em nenhum dos dois eixos (Progressão Funcional e Tempo de Serviço/Contribuição).
- **Situação no sistema:** o classificador já exclui vacância do escopo (`fora_escopo` → `VACANCIA`; na base de 30/11 eram 39 atos). Nada muda nos números; esta decisão **confirma e protege** essa exclusão: um ato de vacância não deve virar decisão, nem ir para "Outros", nem contar nos indicadores, mesmo que a GEDIV seja citada no cabeçalho.
- **Como garantir:** qualquer mudança futura que reclassifique vacância exige ordem expressa dela e nova `VERSAO_REGRAS` (D-10). Na conferência (planilhas e amostra), uma linha de vacância que apareça como decisão deve ser marcada como erro ("não é GEDIV").

## D-39 · Planilha CORRETA da amostra de conferência (D-15): "amostra-conferencia-2026-12-01-CERTO" (01/12/2026)
- **Decisão da responsável:** o documento correto da amostra de conferência é a planilha nativa do Google **"amostra-conferencia-2026-12-01-CERTO"**, na subpasta **Auditorias** do Drive do projeto (D-38). Ela tem 30 linhas (sorteio com semente fixa 20261130, confiança ALTA) e 19 colunas: A ID_Decisao, B Resenha_Ano, C Data_Publicacao, D Edicao_DOE, E Pagina_PDF, F Link_PDF_Oficial, G Eixo, H Modalidade, I Condicao, J Resultado, K Grupo_ou_Subcategoria, L Servidor, M Matricula, N Processo, O Cargo, P Nivel_ou_Classe_Lido, Q "Confere? (Sim/Não)", R "Campo errado", S "Observação". A aba "Resultado" calcula a taxa de erro (o limite de erro é dela).
- **Não usar:** `amostra-conferencia-2026-12-01.xlsx` (mesma amostra, arquivo Office, sem o sufixo "-CERTO") nem `amostra-auditoria-D15-2026-11-30.xlsx` (versão antiga de 17 colunas, sem Cargo e Nível). Ficam como cópia de segurança, sem apagar.
- **Respostas:** a conferência (pessoa ou extensão do Chrome) escreve só em Q, R e S; a correção vai na Observação no formato `Campo=valor`. `consolidar-gabarito` e `medir-precisao` leem esse formato. (02/12/2026: `medir-precisao` só passou a ler de fato as colunas desta amostra, Resenha_Ano, "Confere? (Sim/Não)" e Observação, nesta data; antes devolvia COLUNA_AUSENTE. Um "Não" sem `Campo=valor` na Observação é contado à parte, por campo, sem sumir da medida.)
- **Link:** não é registrado aqui (repositório público). Está no documento consolidado do Drive.

## D-38 · O Drive padrão de TUDO é a pasta do projeto (01/12/2026)
- **Ordem da responsável:** "o drive padrão para tudo será sempre o do projeto". Toda planilha, documento ou arquivo criado no Drive por qualquer chat ou agente (Resoluções, Dúvidas, Antigravity, extensão do Chrome) vai para a pasta do projeto no Drive ou numa das suas subpastas, e não em outro lugar.
- **Subpastas existentes:** `backups`, `documentos`, `Auditorias`, `Planilhas`, `DOCS GERADOS YLENA`. Proposta de uso: `Planilhas` (planilhas e gabaritos), `Auditorias` (amostras e relatórios de conferência), `documentos` (cópias dos docs do projeto, D-34), `backups` (backups cifrados).
- **Link da pasta:** NÃO é registrado aqui (o repositório é público). Está no documento consolidado do Drive, aba "Links", e ela pode colar de novo quando um chat novo pedir.
- **Regras que continuam valendo:** dados com nomes e matrículas nunca vão para o repositório; nada é apagado ou movido de lugar no Drive sem autorização dela.

## D-37 · ORDEM EXPRESSA da responsável: PUBLICIZAR os dados, esconder APENAS PARTE DA MATRÍCULA (01/12/2026)
- **Ordem, nas palavras dela:** "ORDEM EXPRESSA: PUBLICIZAR DADOS, ESCONDER APENAS PARTE DA MATRÍCULA".
- **Alcance (revisa D-17 e D-36 para o site público):** os dados dos atos, como publicados no Diário Oficial (nome, processo, cargo, grupo, classe/nível, resultado, resenha, data e link do DOE), podem ir ao site público. **A única ocultação é parte da matrícula.** Não há anonimização adicional do nome.
- **Máscara da matrícula:** padrão já existente, `mascarar_matricula` (opção B, D-12): mostra só os 3 primeiros dígitos (`123.***-*`). Se ela quiser outro padrão (por exemplo, só os 2 últimos dígitos), basta dizer.
- **O que esta decisão NÃO faz sozinha:** não publica nada. A publicação segue a regra de D-36: antes do deploy, apresentar a ela **exatamente o que irá ao ar** e aguardar o "pode publicar". Nenhuma publicação foi feita por causa desta ordem.
- **O que ainda não está implementado (trabalho futuro):** hoje o pacote do site (`scripts/preparar_pacote_oficial_pages.py`) e a validação `observatorio/operacao/preliminar.py` **recusam** nome e matrícula, e o CSV público usa só iniciais. Será preciso um modo de publicação "com dados" que mantenha: matrícula mascarada, nada de PDFs e bancos, só decisões conferidas ou marcadas como "em conferência" com aviso visível, e testes que provem que nenhuma matrícula completa vaza.
- **02/12/2026 — modo "com dados" construído (ainda NÃO publicado):** `exportar-publico` gera `publico.json` (nome, processo e cargo; lotação e trecho vazios; matrícula já mascarada no próprio arquivo, só os 2 últimos dígitos, que é o que a interface aprovada de 29/10 mostra; só decisões confirmadas pelas leituras; barreira que recusa o arquivo se qualquer matrícula completa lida aparecer em algum campo). O pacote do site usa `publicacao/publico.json` se existir (precedência sobre o preliminar). **Padrão da máscara a confirmar com a responsável** (aqui: 2 últimos dígitos; a opção B mostrava os 3 primeiros).
- **Recomendação registrada (não é regra):** guardar por escrito a autorização institucional da SEAD/GEDIV para esta publicação.

## D-36 · Dados dos servidores completos (sem anonimização) nos CSVs, planilhas e painel — revisão da D-17 (30/11/2026)
- **Decisão da responsável (revisa D-17):** "Os dados dos servidores (nome, matrícula, processo) entram completos nos CSV, planilhas e painel, como foram publicados no Diário Oficial. NÃO anonimizar nada. São dados já públicos."
- **Regra de higiene preservada:** não escrever nomes, matrículas, processos ou senhas em mensagens de chat, documentação (`docs/`) ou entre sessões. Nos arquivos de dados e no painel eles entram completos, conforme publicados no DOE-PB.
- **Publicação no site público:** continua exigindo aprovação expressa ("pode publicar") após mostrar previamente o que vai ao ar.

## D-35 · Rotina diária adaptada para computador que não fica ligado o dia todo (30/11/2026)
- **Contexto:** o computador local da responsável pode ficar desligado nos horários agendados (09h04/14h04) ou por vários dias seguidos.
- **Decisão da responsável:**
  1. As tarefas do Agendador do Windows passam a ser definidas em **XML oficial v1.2** com `<StartWhenAvailable>true</StartWhenAvailable>` (roda assim que possível após horário perdido), `<MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>` e `<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>`, mantendo execução sem janela (`pythonw.exe`).
  2. Ganham um **3º gatilho extra** (`ObservatorioGEDIV-Coleta-Logon`): **ao fazer logon**, com atraso de **5 minutos** (`<Delay>PT5M</Delay>`).
  3. A rotina consulta a cobertura (`janela_por_cobertura`) para recuperar **todas as lacunas desde o último dia `COMPLETO`** (dividindo automaticamente em blocos de até 30 dias quando a ausência superar 31 dias), mantendo a trava `.rotina.lock` e a idempotência.
- **Limite:** a aplicação nas tarefas do Windows (`agendar-windows --aplicar`) só é executada após apresentação prévia do plano/XML e `"pode aplicar"` expresso da responsável.

## D-34 · Regra permanente de cópia da documentação em `C:\GEDIV\documentos` (30/11/2026)
- **Decisão da responsável:**
  1. Toda documentação nova ou alterada (`docs/*.md`) deve ganhar também uma cópia em `C:\GEDIV\documentos` com a data no nome do arquivo (`AAAA-MM-DD_<NOME>.md`), **sem dados pessoais e sem a frase-senha**.
  2. Ao terminar cada etapa, listar os arquivos novos dessa pasta e o caminho completo, para a responsável subir ao Google Drive.
  3. A versão oficial é sempre a do repositório (`docs/`); `C:\GEDIV\documentos` é apenas cópia de leitura.
  4. **Nunca** colocar nada de `C:\GEDIV\dados` nem de `C:\GEDIV\chaves` em `C:\GEDIV\documentos`.

## D-33 · Backup cifrado ampliado (diário leve vs completo), cópia para Google Drive, retenção segura e verificação semanal (30/11/2026)
- **Contexto:** proteger o projeto contra falha do computador local sem custo, mantendo a cifra AES-256-GCM + scrypt e a restauração exclusivamente em pasta nova.
- **Decisão da responsável:**
  1. **Backup diário leve (`--leve`, padrão na rotina diária):** inclui `observatorio.sqlite3`, `contas.sqlite3`, `processos.sqlite3`, `treino/`, `revisao/` e `exportacao/`; **não** inclui `acervo/` de PDFs. **Backup completo (`--completo`):** inclui `acervo/` e roda só sob demanda ou no máximo 1 vez por semana (`GEDIV_BACKUP_COMPLETO_SEMANAL=1`). Comando `--estimar` informa o tamanho estimado de cada tipo (somente leitura).
  2. **Cópia para Drive e retenção segura:** variável `GEDIV_BACKUP_DRIVE_DIR` copia `.gedivbak` e `.sha256` atomicamente para a pasta sincronizada pelo Google Drive; retenção mantém os últimos **14 diários** e **4 semanais**, só toca em `gediv-*.gedivbak`/`.sha256`, nunca apaga o mais recente, **aborta sem apagar nada se o último backup falhar na verificação**, e suporta `--simular` (`GEDIV_BACKUP_RETENCAO_SIMULAR=1`) para mostrar o que seria apagado antes de apagar.
  3. **Verificação semanal:** comando `verificar-backup` restaura o último backup em pasta temporária, valida SHA-256 + integridade dos bancos e devolve contagens, apagando a pasta temporária ao final.
  4. **Frase-senha:** fica fora de `C:\GEDIV\dados`, fora da pasta do Drive e fora do repositório Git (documentado em `docs/RECUPERACAO.md`).

## D-31 · Espelhamento público parcial dos indicadores e gráficos, com `Processos (planilha)` só leitura e sem upload (30/11/2026)
- **Pedido da responsável:** espelhar no site público os mesmos números agregados do painel privado (abas, filtros à esquerda, cartões e gráficos principais), **sem** a lista nominal da direita e **sem** o ícone de upload no cartão `Processos (planilha)` na tela pública.
- **Como foi feito:** `observatorio/operacao/preliminar.py` passou a incluir `processos_planilha_total` (inteiro agregado, zero PII) e aceitar período completo quando `--inicio`/`--fim` não forem informados; `scripts/preparar_pacote_oficial_pages.py` injeta `meta.processosPlanilha` no pacote público e oculta `.right-pane` e `#kpiProcUpload` no modo `estado-preliminar`; `scripts/construir_painel_unificado.py` exibe o cartão `Processos (planilha)` em modo público **somente com o número total agregado**, sem ícone de upload e não clicável (0 cores novas). Nada foi publicado no site (segue aguardando autorização expressa).

## D-30 · Seção "Processos (planilha)": Excel diário, acumulativo, com login e senha na importação (29/11/2026)
- **Pedido da responsável:** nova seção conectada a frontend, backend, planilhas e dados, atualizada todos os dias por importação de Excel; **pedir login e senha para importar**, por ser dado que pode mudar todo o painel. Nome pedido: "Processos" (no cartão ficou "Processos (planilha)" para não confundir com o cartão "Processos" já existente de decisões; o rótulo é a constante `ROTULO_CARTAO` em `scripts/construir_painel_unificado.py`). Planilha modelo: ela envia em 30/11/2026; o importador reconhece colunas por sinônimos e guarda colunas desconhecidas como extras.
- **Comportamento:** acumulativo (não duplica o processo; vazio não apaga; quem sumiu continua), histórico de campos alterados, cada importação auditada (autor, arquivo, SHA-256, contagens), mesmo arquivo não importa duas vezes. Dados em `processos.sqlite3` (pasta privada, fora do Git). Liga cada processo ao que o Diário Oficial já publicou.
- **Segurança:** só a gerência autenticada vê a seção (nunca o público nem o snapshot público); importar exige conta **admin** com sessão aberta **e** usuário e senha digitados de novo no envio (a mesma conta; tentativas contam para o bloqueio; recusas e importações ficam na auditoria). Credencial técnica legada não importa.
- **Código:** `observatorio/processos/planilha.py`, rotas `GET /api/processos`, `/api/processos/historico`, `/api/processos/modelo.xlsx`, `POST /api/admin/processos/importar`; interface gerada por `scripts/construir_painel_unificado.py` (sem cor nova).

## D-29 · Planilha diária de dúvidas em Excel (`.xlsx`) com listas em colapso, coluna Motivo e comando `aplicar-duvidas` (29/11/2026)
- **Pedido da responsável:** apresentar as dúvidas em uma planilha do dia com opções em colapso (listas suspensas) e campo livre para escrever o motivo, e aplicar respostas por comando separado com trava de versão e auditoria.
- **Como foi feito:** `observatorio/painel/exportacao.py` passou a suportar `<dataValidations>` OOXML (listas suspensas nativas no Excel/LibreOffice/Sheets, sem dependências externas); `gerar-duvidas` gera `duvidas-do-dia-AAAA-MM-DD.xlsx` (com `Impressao_Digital`, `Data_Original_Republicacao`, listas em colapso em `Concorda`, `Acao`, `Consultei_PDF` e `Campo_Corrigido`, e coluna livre `Motivo`), mantendo os CSVs anteriores; novo comando `aplicar-duvidas` valida `Impressao_Digital`, exige confirmação de consulta ao PDF, aplica `CONFERIR`/`REJEITAR`/correções via `observatorio.revisao.servico` com trilha de auditoria e grava relatório `duvidas-relatorio-*.csv`.

## D-28 · Leitura completa da palavra "republicação": data original no filtro ou `N/A` (29/11/2026)
- **Decisão da responsável:** fazer a leitura completa da palavra `"republicação"` (e suas flexões/OCR); nas republicações com data original, colocar a data original no filtro de data; nas que não tiverem data original identificada (ex.: Res. 292/2026 e 009/2026), marcar `N/A`.
- **Como foi feito:** `VERSAO_REGRAS_BASE` elevada para `gediv-2026.11.29-7` (`VERSAO_REGRAS` = `gediv-2026.11.29-7+AST+SFT`, D-10); reconhecedor em `classificador.py` cobre todas as flexões de `republicação` sem capturar `REPÚBLICA`; `republicacao.consolidar()` mantém a data original no filtro quando existe e grava `data_original = "N/A"` quando ausente; títulos em `Outras publicações` e coluna `Data_Original_Republicacao` da planilha diária exibem `N/A` quando não há data.

## D-27 · Hierarquia DEREH/GEDIV na SEAD: foco nos 2 eixos da GEDIV (29/11/2026)
- **Decisão da responsável:** a DEREH é hierarquicamente superior à GEDIV na SEAD; atos cujo cabeçalho cita apenas a DEREH nos dois eixos homologados podem ser contados, mantendo o foco estrito nos itens dos dois eixos da GEDIV e preservando a sinalização de vínculo `NAO_EXPRESSO` para transparência e auditoria.

## D-26 · Atos avulsos, normas (inclusive alteração na lei) e temas fora dos 2 eixos ocultos por enquanto (29/11/2026)
- **Decisão da responsável:** "tema que vai ficar de fora agora: atos, normas" / "remover alteração lei no momento; deixa apenas as publicações já homologadas dos 2 eixos".
- **Como foi feito:** ampliação de `indicadores.OUTRAS_OCULTAS_POR_ENQUANTO` para `{PORTARIA, ATO_NORMATIVO, ALTERACAO_LEI, TEMA_FORA_DOS_EIXOS}`, refletida em `outras_publicacoes()`, em `_resumo_outras_publicacoes()` e na geração de `duvidas-para-conferir.csv`. **Nada é apagado do banco:** todas as linhas continuam na tabela `outra_publicacao` (`incluir_ocultas=True` devolve tudo para futuras seções próprias).
- **Permanecem visíveis:** todas as decisões dos dois eixos homologados (Progressão Funcional e Tempo de Serviço/Contribuição), o Abono de Permanência (mesmo quando publicado como portaria) e os avisos de `REPUBLICADO_POR_INCORRECAO` referentes às resenhas dos dois eixos.

## D-25 · Pontuação perdida em "PROGRESSÃO , FUNCIONAL" tolerada pelo reconhecedor (29/11/2026)
- **Contexto:** na Resenha 415/2026 a extração do PDF produziu vírgula solta entre as palavras ("PROGRESSÃO , FUNCIONAL VERTICAL"), fazendo o ato cair em Outros.
- **Decisão técnica:** `PAT_PROGRESSAO` passa a tolerar pontuação intercalada (`[\s,.;:|-]+`) sem flexibilizar os requisitos de grupo ou modalidade (`VERSAO_REGRAS_BASE` `gediv-2026.11.29-4`, seguida por `-5` com cargo truncado em `TEC. ADM` homologado pela responsável).

## D-24 · Portarias e Atos normativos ocultos na seção Outros, por enquanto (29/11/2026)
- **Decisão da responsável:** "vamos remover portarias e atos por enquanto" e "futuramente iremos criar outras seções do site para essas informações".
- **Como foi feito:** ocultação **só de tela** (`indicadores.OUTRAS_OCULTAS_POR_ENQUANTO = {PORTARIA, ATO_NORMATIVO}`). **Nada é apagado:** as linhas seguem na tabela `outra_publicacao` e o leitor continua classificando esses atos; `outras_publicacoes(..., incluir_ocultas=True)` devolve tudo, para alimentar as seções próprias futuras. Esvaziar a lista devolve tudo à tela atual.
- **Exceção:** Portaria que trate de **Abono de Permanência** não some (da GEDIV, confirmado por ela).
- **Continuam em Outros:** Republicado por incorreção, Alterações na lei e Tema GEDIV fora dos eixos.
- **Para as futuras seções (a definir com a responsável):** uma para Portarias, outra para Atos normativos (e talvez Alterações na lei), cada uma com listagem, filtros por data e link para o PDF.

## D-23 · Seção "Outros": leitor atento ao que vem logo abaixo das tabelas, só na seção da GEDIV (29/11/2026)
- **Pedido da responsável:** "organizar dados: alguns estão errados e outros sem conferência. Exemplo: a Resenha 473/2026 se trata de republicar por incorreção. O leitor deve se atentar a partes do Diário (somente da seção GEDIV) se existe alguma informação de republicar logo abaixo das tabelas."
- **Regra implementada** (`VERSAO_REGRAS` `gediv-2026.11.29-3`): a republicação só vale se o carimbo estiver **no título do ato** ou **logo abaixo da tabela** (últimas linhas do ato e até 6 linhas depois dele, **também depois do "Publique-se"**), sem atravessar o cabeçalho de outra unidade ou outro ato. Reconhece "REPUBLICADO", "REPUBLICAR" (infinitivo, como na 473/2026), "REPUBLICAÇÃO", "por incorreção" e "para correção", com letras trocadas pelo OCR. Uma menção a "republicar" no meio do texto, ou o carimbo de outra seção, **não** republica o ato. A data da publicação original sai de "Publicado no D.O.E. edição do dia ...".
- **Aba Outros:** a linha mostra o **tipo** da publicação (Republicado por incorreção, Portaria, Ato normativo, Abono de Permanência...) em vez de "Outro ato GEDIV"; avisos e portarias **não têm resultado "Deferido"** (não são decisões); o aviso de republicação diz "publicação original em dd/mm/aaaa".
- **Efeito sobre os números:** as decisões da tabela da republicação continuam sendo lidas e passam a contar **uma vez**, com a data do original (D-19). O aviso na aba Outros é só informativo.
- **Verificação:** `diagnostico-desconhecidos` (bloco `6_outros_publicacoes`) lista até 40 títulos por tipo para a responsável marcar o que está errado ou sem conferência.

## D-22 · Progressão Horizontal lida e organizada por nível no painel (29/11/2026)
- **Pedido da responsável:** "adicione a leitura e, organizadamente, no site, a Progressão Horizontal".
- **Leitura:** o classificador já extrai `nivel_anterior` e `nivel_atual` (algarismos romanos I–X ou "NÍVEL n") do fim de cada linha da tabela; quando o ato publica **classes A–F** numa horizontal, guarda `evolucao_lida` sem converter.
- **Apresentação (aba Progressão Horizontal e filtro Horizontal):** cartão "Progressões Horizontais (níveis)": uma barra por **nível de destino** (deferidos e indeferidos, com as transições no detalhe) e, separado, **"Sem nível lido (por motivo)"**: indeferidas, deferidas sem nível lido e publicadas em classes. A nota de fechamento soma tudo: "N com nível + … = T Horizontais". Respeita período, grupo e filtros.
- **Equivalência definida pela responsável:** **"NÍVEL 4" = "IV"** (1 a 10), e as progressões horizontais **devem aparecer em algarismos romanos**. Implementado na raiz (`VERSAO_REGRAS` `gediv-2026.11.29-2+AST+SFT`): o classificador grava `nivel_anterior`/`nivel_atual` em romano (tabela, detalhe, planilhas e painel mostram o mesmo); o texto como saiu no DOE fica em `nivel_publicado` ("NIVEL 3 → NIVEL 4"); a correção manual de nível também é normalizada.
- **Cartão próprio, lado a lado com o Vertical A–F (29/11/2026):** a responsável não encontrava a Horizontal porque ela só trocava com o cartão Vertical ao mudar de aba. Agora é um cartão separado (`levelCardH`) que aparece na Visão geral e na aba Horizontal; o Vertical aparece na Visão geral e na aba Vertical.
- **Disposição (pedido da responsável):** o cartão **Vertical A–F fica ao lado do Horizontal**, na mesma linha; "Progressão por grupo" passa a ocupar uma linha própria acima dos dois.
- **Seta "Ver transições e diagnóstico ↗" também na Horizontal** (pedido da responsável, que a via só no Vertical): abre a janela das progressões horizontais com todos os níveis I–X, as transições lidas, o texto como saiu no DOE e os motivos sem nível lido, com os totais fechando.
- **Seta ⤢ no topo dos dois cartões** (pedido da responsável): abre a janela das progressões (Vertical A–F ou Horizontal por níveis), como o ícone do cartão "Publicações e processos". Além do link "Ver transições e diagnóstico ↗" no rodapé.
- **Seta ↗ em cada nível (pedido da responsável: "é em cada nível, antes estava assim"):** cada linha dos cartões Vertical (A–F e situações sem nível) e Horizontal (I–X e situações sem nível lido) tem uma seta que abre a janela **daquele nível**: resumo (total, D/I, % do universo), grupos, transições lidas, como saiu no DOE (horizontal) e a lista dos registros (até 300, mais recentes). O clique na seta não aciona o filtro da linha. Busca no histórico do código (desde a importação, `45742fa`): as linhas de nível nunca tiveram seta; só existia o link do rodapé "Ver transições e diagnóstico ↗". A seta foi construída conforme descrita.
- **Todos os níveis aparecem no cartão:** a escala **I a X** completa, com "—" nos níveis sem decisão. A escala de I a X é o máximo que o sistema reconhece; a responsável deve confirmar se a escala real termina antes.
- **Site público preliminar:** a exportação passa a levar só o nível/classe de `detalhe` (lista fechada e valores validados por padrão), nunca outro campo.
- **Verificação:** pendente de conferência com PDFs reais de resenhas horizontais (a leitura depende do formato real da tabela). Medir com `diagnostico-desconhecidos`.
- **Arquivos:** `scripts/construir_painel_unificado.py` (fonte), `index.html` (gerado), `observatorio/operacao/preliminar.py`.

## D-21 · O que são os "desconhecidos" do painel (29/11/2026)
Princípio do classificador: **o que está ausente ou ambíguo fica "não informado" e nunca é preenchido** (docstring de `classificador.py`). Os quatro grupos que a responsável perguntou:
1. **Modalidade pendente** (`_tema_progressao`): ato de Progressão Funcional em que o preâmbulo não diz VERTICAL nem HORIZONTAL, ou diz os dois. Pendência: "modalidade da progressão não identificada de forma inequívoca".
2. **Subcategoria pendente de conferência** (`avaliar_subcategoria`/`_tema`): ato de Tempo de Serviço cujo assunto não casa com as 8 subcategorias (TS-01 a TS-07 e Abono) ou cita um assunto específico sem o requisito (ex.: TS-04 sem "interesses particulares"). O ato é de Tempo de Serviço, o assunto fica em branco para a gerência.
3. **Grupo não informado** (`avaliar_grupo`): grupo ausente no preâmbulo, **mais de um grupo no mesmo ato**, ou expressão ainda sem homologação ("STF"; "TEC. ADM" só vale com cargo compatível, homologado em 29/11/2026).
4. **Sem nível A–F efetivado** (`indicadores.classificar_nivel_vertical`): Progressão Vertical sem classe de destino: **Indeferidas** (não há classe a efetivar), **Deferidas sem nível** (classe não publicada ou não lida), **Inconsistência A–F** (sem avanço, invertida ou fora da faixa) e **A–F não se aplica** (estrutura com níveis romanos/numéricos).
- **Medição:** `python -m observatorio.operacao diagnostico-desconhecidos --dados C:\GEDIV\dados` (só contagens, motivos e números de resenha).

## D-20 · Cartões "Refeitos" e "Sem efeito" ligados aos eventos reais da base (29/11/2026)
- **Decisão da responsável:** "mude o cartão para ter números reais, e não criados por você; ele deve estar conectado com a base."
- **Antes:** em "Em conferência" os dois cartões ficavam em "—" ("Vínculo ainda pendente"), porque só contavam eventos validados.
- **Agora (painel privado):** mostram a contagem **dos eventos que estão na base** (republicação, retificação, correção, tornado sem efeito), excluídos os rejeitados, respeitando o período e os filtros, e rotulados **"a conferir"**. O número "conferido" continua exigindo a validação do vínculo (regra da Especificação V3). Nenhum número é criado: tudo vem do banco.
- **Site público preliminar:** continua "—" (os eventos não são publicados; um zero ali seria um número inventado).
- **Arquivos:** `scripts/construir_painel_unificado.py` (fonte) e `observatorio/web/unificado/index.html` (gerado; teste de reprodutibilidade aprovado).

## D-19 · Regra de vínculo com a GEDIV e conteúdo do painel (29/11/2026)
- **Hierarquia de busca definida pela responsável:** (1) seção "Secretaria de Estado da Administração" do DOE; (2) dentro dela, a "Gerência Executiva de Concessão de Direitos e Vantagens" (com variações de abreviação).
- **Regra 1:** ato que cita **só a DEREH**, sem a GEDIV no texto, **não conta como GEDIV**, **exceto Abono de Permanência concedido**.
- **Regra 2:** forma do nome aceita: "Gerência Exec. de Concessão de Direitos e Vantagens" (o classificador já reconhece "Gerência Executiva", "Ger. Exec.", "Conc." e "GEDIV").
- **Regra 3 (conteúdo do painel de progressões e tempo de serviço):** deferimentos e indeferimentos, **classe** e **grupo**.
- **Esclarecimento da responsável (29/11/2026, depois de ver as Resenhas 174 e 216):** as progressões assinadas só pela DEREH (como 174, Grupo TEC. ADM., e 216, Grupo GAJ) **ficam no painel**. A regra de vínculo **não muda**: atos de progressão e de tempo de serviço da DEREH sem a GEDIV no texto continuam como candidatos NAO_EXPRESSO, sinalizados. A "Regra 1" acima fica sem aplicação.
- **Homologação:** **"Técnico Administrativo = AST"** homologado pela responsável em 29/11/2026 e registrado em `homologacoes.json` (questão Q1 resolvida). `VERSAO_REGRAS` passa a `gediv-2026.11.24-1+AST`. STF = SFT continua pendente. A equivalência ainda exige cargo compatível no ato (TECNICO ADMINISTRATIVO).
- **Homologação "STF = SFT" (29/11/2026):** a responsável definiu a regra "STF = SFT" e ela foi registrada em `homologacoes.json`. `VERSAO_REGRAS` passa a `gediv-2026.11.29-1+AST+SFT`. A equivalência **continua exigindo evidência no ato**: enquadramento fiscal/tributário ou cargo compatível, sem outro grupo no mesmo ato e sem cargo incompatível (caso contrário o grupo fica "não informado", com pendência).
- **Estado anterior da regra 1 (superado):** registrada, ainda NÃO aplicada. Testada em 29/11: aplicá-la quebra 70 testes (a base de testes usa atos só da DEREH como GEDIV candidato) e pode retirar do painel uma parte grande das 3.702 decisões (ex.: Resenhas 174 e 216, que citam só a DEREH). Antes de aplicar: medir o impacto (atos EXPRESSO × NAO_EXPRESSO no banco dela) e obter a confirmação dela. Forma prevista de aplicar: chave versionada em `homologacoes.json` (altera `VERSAO_REGRAS`, como as equivalências), sem quebrar a base de testes.
- **Confirmações da responsável (29/11/2026):** (1) a coluna "Classe" é uma **letra** (A–F); (2) republicação "por incorreção" e "para correção" valem **o conteúdo corrigido com a data da publicação original**. Medição no PC dela: **47 atos aparecem em mais de uma edição**.
- **Implementado em 29/11/2026 (`VERSAO_REGRAS` `gediv-2026.11.29-1+AST`):** (a) carimbo de republicação tolerante ao OCR ("Republlcado por lncorreçao") com a data original ("edição do dia 11/04/2026" ou "de 09 de janeiro de 2026"), guardada na pendência "publicação original em AAAA-MM-DD"; (b) classe de destino lida mesmo quando a anterior não é legível (nunca presumida; observação "classe anterior não lida"); (c) `observatorio/painel/republicacao.py`: uma decisão republicada conta **uma vez**, com a data do original e o conteúdo corrigido; decisão só no original segue vigente; só na republicação é acréscimo; se o original não está no acervo, vale a republicação com a data do carimbo; conferência humana do original prevalece. Nada é apagado do banco. Comando `relatorio-republicacao` (só contagens).
- **Pendentes (anterior):** homologação formal de "TEC. ADM = AST" (exige o ato de homologação no registro); correção da leitura da classe anterior (letra "A" lida como símbolo); tratar republicação ("Republicado por incorreção") como não original.

## D-18 · Conferência de treino com dados completos no PC dela (29/11/2026)
- **Decisão da responsável:** "Esqueça anonimização. Estou no meu PC, mande os dados completos." Vale **só para a tela e as pastas privadas do PC dela** (`C:\GEDIV\dados\treino`): `ficha-treino` mostra nome, matrícula e processo completos. **Não muda** a regra de que o Git e o site público não recebem dado pessoal; a forma de anonimizar o público continua a definir (D-17).

## D-17 · Dados completos no painel privado; anonimização só no público (28/11/2026)
- **Decisão da responsável:** "vamos anonimizar os dados somente no público e eu falarei como. O painel privado pode conter os dados."
- **Painel privado** (computador dela ou futuro servidor com login, B-08): mantém todos os dados (nome, matrícula, processo, lotação, cargo, trecho e PDF). Continua fora do Git e de qualquer lugar público.
- **Site público:** só recebe dados anonimizados. **A forma de anonimizar será definida pela responsável.** Até ela definir, vale o que já está em vigor: agregados sem nenhum dado individual (D-16) e CSV público com iniciais e matrícula na opção B (D-12), este sem publicação autorizada.
- **Não muda:** o repositório continua sem dados pessoais (regra 1 do AGENTS.md).

## D-16 · Publicação PRELIMINAR de novembro/2026 no site público (28/11/2026)
- **Decisão da responsável:** "Autorizo publicar no site público os dados agregados de novembro de 2026 (01/11 a 25/11), como PRELIMINARES, em conferência, com aviso visível. Sem nomes, matrículas ou CSV. Esta decisão altera a regra D-08 apenas para este caso."
- **Implementação:** `exportar-preliminar` (no PC dela) gera `publicacao/preliminar.json` a partir do banco privado: só decisões originais em conferência do período, sem nome, matrícula, lotação, cargo ou trecho; processo trocado por código sequencial (P-0001), só para contar. Verificação fechada antes de gravar e antes de publicar. O site mostra a faixa "Dados PRELIMINARES · em conferência (01/11 a 25/11/2026)"; exportação de lista continua bloqueada.
- **Limite:** vale só para esse período; outro período exige nova autorização.

## D-15 · Escopo, grupos e Abono de Permanência (28/11/2026)
- **Decisões da responsável** (pelo chat de dúvidas, encaminhadas com a autorização dela):
  1. **Abono de Permanência pertence à GEDIV.** O enquadramento como 8ª subcategoria do eixo Tempo de Serviço (`ABONO_PERMANENCIA`, D-10) fica **provisório, a confirmar no documento oficial** "Eixos e grupos da GEDIV" (que lista 7). Na interface, só sai de "Outros benefícios" para Tempo de Serviço depois da confirmação dela.
  2. **Nome oficial:** "Gerência Executiva de Concessão de Direitos e Vantagens" (igual ao cabeçalho do DOE e ao D-14), em todos os documentos e prompts.
  3. **Escopo (caminho B):** Observatório do DOE + página de **referência** (grupos, leis, estado de homologação, cobertura). Gestão individual de direitos funcionais fica **fora do escopo** até decisão formal (cadastro funcional, base legal e avaliação de impacto LGPD).
  4. **Grupos oficiais:** os 16 do catálogo (MAG, SSA, GAJ, FAP, AST, ANS, ESP, DPS, SFT, OSPB, GPC, SEI, SAT, ACI, PPGG, INT). A hipótese de "22 grupos" foi descartada por falta de comprovação.
  5. **Art. 9º, §2º da Lei 14.386/2026:** pendente; não bloqueia o Observatório.
  6. **Conferência:** não conferir todo o acervo. 20 DOEs de treino como gabarito; o resto por alerta e amostragem, por ato; o aprendizado de máquina só ordena a fila depois de cerca de 200 conferências (D-13).
- **Esclarecimentos registrados:** "Condicional" é **condição** (Plena, Condicional, Não informada), dimensão separada da modalidade; grupo não se aplica a Tempo de Serviço e vem do preâmbulo, nunca do cargo da linha; TEC. ADM. segue separado de AST até homologação (D-09). **A verificar:** o catálogo reconhece "profissionais de Educação" como MAG, mas a questão Q4 em `docs/homologacao/questoes-pendentes-gediv.md` segue pendente.
- **Em aberto para a responsável:** até o acervo ser conferido, o site segue sem dados (D-08) ou mostra números preliminares rotulados?

## D-14 · Novo cabeçalho do painel aprovado: "Observatório de Dados GEDIV" (28/11/2026)
- **Decisão da responsável:** layout aprovado por imagem ("Layout aprovado, pode aplicar"). Texto à esquerda "GEDIV · DEREH · SEAD / Gerência Executiva de Concessão de Direitos e Vantagens", logo do Governo da Paraíba em branco, título central "Observatório de Dados GEDIV" com o subtítulo mantido, faixas laranja em cima e embaixo.
- **Escopo:** só o cabeçalho de `observatorio/web/unificado/index.html` (e do modelo sanitizado). O resto da interface aprovada não mudou. Publicar no site exige autorização à parte.

## D-13 · Revisão pela planilha no Drive, amostragem e treino por grifos (26/11/2026)
- **Decisões da responsável (pelo chat de dúvidas, encaminhadas e autorizadas por ela):**
  1. A planilha de revisão pode ir **completa** (com nomes) para o Drive da conta dela, **só** na pasta "02 Base privada - NAO PUBLICAR", sem link público, compartilhada apenas por e-mail. Ela decidiu ciente de que é uma conta pessoal, não institucional.
  2. Aceita o nível **"conferido por amostragem"** para linhas de baixo risco, identificado no CSV público (coluna `Nivel_Conferencia`: individual, amostragem ou rejeitada). Os parâmetros da amostragem (percentual e limite de erro que devolve o lote à conferência individual) são dela.
  3. Quer treinar o sistema **grifando 20 edições do DOE**, para reduzir o trabalho humano aos poucos.
- **Ordem de implementação:** (A) regras de consistência com `Motivo_Alerta` (feito); (B) revisão pela planilha no Drive com trava de versão; (C) leitura dos grifos como gabarito; (D) aprendizado de máquina só para ordenar a fila, depois de cerca de 200 conferências e com critério mínimo de qualidade; (E) medição de qualidade por campo; (F) `Nivel_Conferencia`, `Data_Conferencia`, dicionário de dados e registro diário de mudanças no CSV público.
- **Limites:** a máquina sugere e ordena; quem valida é a responsável. Regras da GEDIV só por homologação (D-10). Nada é publicado sem a autorização dela (D-08).

## D-12 · CSV diário derivado do banco: completo (interno) e público (26/11/2026)
- **Decisão da responsável:** sem orçamento para PDFs na nuvem, o site fica em modo leitura e oferece um CSV organizado, atualizado todo dia. Os PDFs ficam só em `C:\GEDIV\dados`; o SQLite continua sendo a base verdadeira e o CSV é um produto **derivado** dele.
- **Implementação:** comando `exportar-csv` e etapa `exportacao_csv` da rotina diária (09h04 e 14h04). Saída em `<dados>/exportacao/` (fora do Git): `observatorio-completo.csv` (todas as decisões vigentes, uso interno) e `observatorio-publico.csv` (só decisões **CONFERIDAS** de publicação original, sem nome por extenso: iniciais; matrícula **opção B**, só os 3 primeiros dígitos, ex. `123.***-*`; número do processo mantido).
- **Layout:** aba Publicacoes_DOE da planilha-modelo da responsável, com ID da decisão, página do PDF, SHA-256 da edição e versão das regras acrescentados. Status: CONFERIDO = Validado, PENDENTE = Em validação, REJEITADO = Excluído do catálogo.
- **Limite:** o CSV público só vai para o site por promoção auditada e com autorização da responsável (D-08). Risco registrado: processo + iniciais + parte da matrícula podem permitir reidentificação; a responsável escolheu a opção B ciente disso.

## D-11 · Executor PROVISÓRIO da coleta: computador da responsável, pelo Agendador do Windows (25/11/2026)
- **Contexto:** P0-1 comprovado no computador da responsável, no Brasil (C-26). A fonte só aceita acessos do Brasil e ainda não há máquina permanente.
- **Decisão da responsável (25/11/2026):** autorizada **por enquanto** a opção A. O comando `operacao agendar-windows --dados C:\GEDIV\dados --aplicar` cria as tarefas `ObservatorioGEDIV-Coleta-0904` e `-1404`, que rodam `rotina-diaria` às 09h04 e 14h04. Dados e PDFs ficam só em `C:\GEDIV\dados`, fora do Git. Custo: R$ 0.
- **Provisório:** a responsável informou que **a opção será trocada em alguns dias**. Destino previsto: máquina gratuita da Oracle em São Paulo ou máquina da SEAD, com o timer `systemd` de `deploy_autonomo/` (D-05), sem ligar runner ao repositório público. Na troca: copiar `C:\GEDIV\dados` por backup cifrado, restaurar no novo executor, conferir as métricas e só então apagar as tarefas do Windows.
- **Consequência:** a coleta depende do PC ligado nos horários. Com o PC desligado, a execução seguinte recupera os 3 dias anteriores. O piloto de 7 dias pode começar no PC, mas a operação autônoma só será declarada no executor permanente.

## D-10 · Versão das regras `gediv-2026.11.24-1` (24/11/2026)
- **Contexto:** a Fase III pediu um bump único, cobrindo exclusão de normativos, Abono, OCR `OFI` e o enquadramento `AST`. No repositório antigo, o bump reclassificaria bases históricas.
- **Decisão:** no repositório-mãe a base canônica nasce nova, sem dados históricos. A versão foi elevada uma única vez. Quando houver equivalência homologada, a versão recebe um sufixo automático (ex.: `+AST`).
- **Consequência:** reclassificar as bases históricas privadas com esta versão continua dependendo de autorização normativa e deve ser feito sobre uma **cópia**.

## D-09 · Equivalências condicionais só com homologação registrada (F-11, Q1, Q12)
- **Decisão:** `TEC. ADM`→`AST` e `STF`→`SFT` só valem se constarem de `observatorio/gerencias/gediv/homologacoes.json` com o ato de homologação. Mesmo homologada, `TEC. ADM` exige cargo compatível comprovado. Ao lado de `TEC. ADM`, só a sigla `AST` literal dispensa a homologação; a citação da Lei 14.386/2026 não basta.
- **Consequência:** o conjunto-ouro passa de 4/5 para 5/5; os atos ficam sem grupo e com pendência visível no painel até a decisão da GEDIV.

## D-08 · Snapshot público: candidato → promoção auditada → revogação (F-04)
- **Decisão:** a rotina automática nunca publica. O público recebe 503 sem snapshot promovido. Promoção e revogação exigem responsável e justificativa e ficam na trilha de auditoria.

## D-07 · `robots.txt` por URL e por redirecionamento, conforme a RFC 9309 (F-02)
- **Decisão:** o autorizador fica na camada de rede (`Politica.autorizar`) e vale para coleta, lotes e sonda. Um `robots.txt` inacessível (5xx ou rede) significa acesso não permitido.

## D-06 · Backup cifrado próprio (AES-256-GCM, scrypt) com restauração só em pasta nova
- **Contexto:** o `backup.py` citado no dossiê existia só numa cópia local do computador, sem acesso nesta sessão (B-04).
- **Decisão:** implementar com a biblioteca `cryptography`, em blocos autenticados e com manifesto SHA-256. A frase-senha fica fora do Git, sob custódia institucional.

## D-05 · Executor da coleta: runner próprio na rede institucional; nuvem do GitHub só como sonda
- **Contexto:** B-01 (a fonte recusa nuvens estrangeiras).
- **Decisão:** `coleta-diaria.yml` usa `vars.GEDIV_RUNNER`. Sem esse valor, roda a sonda no executor do GitHub e falha de forma visível. A rotina completa só roda com `GEDIV_DADOS_DIR` persistente e privado. Alternativa equivalente: VM Linux com o timer `systemd`.
- **Rejeitado:** proxies, VPN de terceiros ou contorno de bloqueio (vedado pela política de acesso da fonte).

## D-04 · Migração limpa, sem importar o histórico Git antigo
- **Decisão:** cópia dos arquivos comprovados com manifesto de procedência (blob de origem e SHA-256). O histórico antigo fica nos bundles verificados.
- **Consequência:** o repositório-mãe não herda superfícies históricas ainda não auditadas (A-12/F-09).

## D-03 · Interfaces legadas descartadas; Painel Unificado mantido sem alteração visual
- **Decisão:** `painel-publico`, `painel-v2`, `revisao-2910` e o redesign "Clareza" saem da arquitetura. O Painel Unificado é preservado byte a byte.

## D-02 · Base canônica: SQLite relacional v9 + acervo por SHA-256
- **Fonte:** dossiê técnico de 24/11/2026 §08 e decisão da Fase III. Os checkpoints JSON do V2 foram descartados como persistência.

## D-01 · Repositório-mãe: `gedivseadpb-boop/Novo-Observatorio-Painel-GEDIV`
- **Fonte:** objetivo definido pela responsável pelo projeto em 24/11/2026. Substitui a recomendação anterior de consolidar em `Observat-rio-GEDIV-CLAUDE`.

**02/12/2026 (noite) — tela completa atrás do login (D-37 + D-47):** a responsável indicou que o painel certo é o completo (filtros, coluna "Publicações e processos" por resenha, detalhes com nome, matrícula parcial e processo), que ela só via no servidor local. O site da Cloudflare passa a receber `publico.json` (só decisões confirmadas pelas leituras, só os 2 eixos, sem repetição; matrícula só com os 2 últimos dígitos). O comando `concluir` abre antes uma prévia só no PC dela e só envia a tela completa depois de ela digitar PUBLICAR; até lá a rotina continua enviando a versão sem nomes. A tela local (servidor) mistura rejeitadas, outras gerências e o que não foi confirmado, por isso os números diferem. Níveis de acesso (master): decidir depois.
