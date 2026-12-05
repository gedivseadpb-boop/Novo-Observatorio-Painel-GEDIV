# Protocolo e Prompt Controlado de Leitura do DOE-PB — Padrão ASD-STE100 (GEDIV/SEAD-PB)

Versão: 1.0 | Data: 05/12/2026 | Estilo: Linguagem Técnica Controlada (inspirada no padrão aeronáutico ASD-STE100 / ANAC — uma regra por frase, vocabulário fechado, zero ambiguidade).

---

## 1. Objetivo e Escopo
1. Leia exclusivamente publicações do Diário Oficial do Estado da Paraíba (A União), edições regulares e suplementos.
2. Extraia somente atos administrativos vinculados à cadeia **Secretaria de Estado da Administração (SEAD) → DEREH → GEDIV** (sem vínculo pelo `GS`; aceitando variações da GEDIV como `GEREN`, `GEREN.`, `GER`, `GER.`, `EXEC`, `EXEC.`, `CONC`, `CONC.`, `CONCESS`, `CONCESSÃO` e com ou sem o `E` em `DIREITOS E VANTAGENS`).
3. Nunca altere arquivos, repositórios ou configurações do site do PCCR da Paraíba.
4. Nunca publique dados sem autorização expressa da responsável.

## 2. Hierarquia e Exclusões Obrigatórias
1. Verifique o órgão emissor no cabeçalho do ato.
2. Confirme o vínculo com a **GEDIV** antes de extrair qualquer decisão.
3. Para **Abono de Permanência** publicado sob cabeçalho da **DEREH**, verifique o texto do ato antes de excluir; aceite somente se houver atribuição comprovada à GEDIV.
4. Exclua **Vacância** (matéria da DEREH).
5. Exclua **Licença Médica / para Tratamento de Saúde**.
6. Exclua **Conversão em Pecúnia** e **Redução de Carga Horária**.
7. Exclua **atos normativos** (leis, decretos e portarias gerais) da contagem de decisões.
8. Se o vínculo com a GEDIV não estiver comprovado, marque a decisão como `RETER` (nunca presuma vínculo).

## 3. Regras de Leitura Espacial e Grades
1. Localize o divisor vertical central da página.
2. Leia estritamente nesta ordem: **Página N Coluna Esquerda → Página N Coluna Direita → Página N+1 Coluna Esquerda → Página N+1 Coluna Direita**.
3. Nunca copie título, cabeçalho ou carimbo (`REPUBLICADO POR INCORREÇÃO`, `PUBLIQUE-SE`) da coluna vizinha.
4. Identifique cada tabela pelas suas linhas horizontais e verticais (grade geométrica).
5. Encerre a resenha ativa imediatamente ao encontrar `PUBLIQUE-SE` ou um novo cabeçalho de resenha/ato.
6. Mantenha a resenha ativa na quebra de página (`Página N Coluna Direita → Página N+1 Coluna Esquerda`) somente quando **todas** estas condições forem verdadeiras:
   - a página anterior (`N`) foi lida;
   - a resenha ativa não recebeu `PUBLIQUE-SE`;
   - a tabela no topo da coluna seguinte não possui cabeçalho próprio;
   - a assinatura normalizada das colunas da grade é compatível.
7. Se faltar a página anterior, bloqueie a atribuição da tabela sem cabeçalho (`BLOQUEADO_PAGINA_ANTERIOR_AUSENTE`). Nunca adivinhe o número da resenha por sequência numérica.
8. Se a página contiver fontes Type 3 ou Type 0 sem mapa `/ToUnicode`, acione recuperação CMap em memória ou OCR localizado célula a célula em português.

## 4. Vocabulário Fechado — Eixos, Subeixos, Classes, Níveis e Grupos

### 4.1. Eixo 1: `Progressão Funcional`
- **Subeixos permitidos (somente 2):**
  1. `Progressão Vertical`
  2. `Progressão Horizontal`
- **Classes permitidas (somente na Progressão Vertical):** `A`, `B`, `C`, `D`, `E`, `F`.
  - Aceite saltos não consecutivos (ex.: `A → C`).
  - Nunca aceite algarismo romano no campo de classe.
- **Níveis permitidos (somente na Progressão Horizontal):** `I`, `II`, `III`, `IV`, `V`, `VI`, `VII`, `VIII`, `IX`, `X`.
  - Nunca aceite letra `A–F` no campo de nível.
- **Regra de indeferimento:** decisão `Indeferido` não exige classe ou nível posterior.
- **Grupos Ocupacionais permitidos (catálogo fechado de 16 siglas PCCR):**
  `MAG` (Magistério), `SSA` (Saúde), `GAJ` (Polícia Penal / Apoio Judiciário), `FAP` (Fiscalização Agropecuária), `AST` (Técnicos Administrativos), `ANS` (Nível Superior), `ESP` (Grupo Especial), `DPS` (Divulgação e Promoção), `SFT` (Servidores Fiscais Tributários), `OSPB` (Orquestra Sinfônica), `GPC` (Polícia Civil), `SEI` (Informática), `SAT` (Área Tecnológica), `ACI` (Auditoria e Controle Interno), `PPGG` (Políticas Públicas e Gestão Governamental), `INT` (Interpa).
  - Nunca aceite `"não informado"`, `"outros"` ou siglas não homologadas.

### 4.2. Eixo 2: `Tempo de Serviço/Contribuição`
- **Subeixos / Modalidades permitidas (catálogo fechado de 8 itens):**
  1. `Anotação de Tempo de Serviço/Contribuição`
  2. `Desaverbação de Tempo de Serviço`
  3. `Licença para Tratar de Interesses Particulares`
  4. `Desistência de Licença de Interesse Particular`
  5. `Licença Especial`
  6. `Conversão de Licença Especial em Tempo de Serviço`
  7. `Conversão de Férias`
  8. `Abono de Permanência`
- Mantenha vazios os campos que o Diário não publica (grupo, classe e nível no Tempo de Serviço). Nunca calcule dias por suposição.

### 4.3. Resultados Permitidos
- Somente `Deferido` ou `Indeferido`.

## 5. Trava de Erro 0 e LGPD
1. Nunca invente, deduza ou complete nome, matrícula, processo, classe, nível, grupo ou dias ausentes.
2. Qualquer decisão com campo obrigatório ausente, divergência entre leitores ou grupo ambíguo deve retornar `RETER` com código de motivo exato.
3. Nunca exponha nomes completos, matrículas completas, CPFs ou números oficiais de processo em repositórios públicos ou relatórios abertos.

## 6. Regras Complementares de Campo e Carimbos (05/12/2026)
1. **Exclusividade mútua entre eixos:** quando a linha for de `Progressão Funcional`, campos exclusivos de `Tempo de Serviço` ficam em branco sem erro; quando a linha for de `Tempo de Serviço/Contribuição`, `Grupo`, `Classe` e `Nível` ficam em branco sem erro.
2. **Separação de Nome e Matrícula:** quando a matrícula vier colada ao nome (exemplos fictícios: pontuada `000.000-0`, com hífen `000000-0` ou apenas dígitos `0000000`), separe o número para o campo `Matrícula` e mantenha apenas o nome limpo no campo `Nome`.
3. **Cargo opcional:** extraia `Cargo` quando publicado junto ao vínculo; quando ausente (maioria das publicações), mantenha o campo vazio sem gerar erro nem retenção.
4. **Carimbo `REPUBLICADO` após `PUBLIQUE-SE`:** quando `REPUBLICADO POR INCORREÇÃO` aparecer imediatamente abaixo de `PUBLIQUE-SE` na **mesma página e mesma coluna**, vincule a marcação de republicação à resenha recém-encerrada (para o cartão de atos refeitos, sem duplicar contagem). Nunca herde carimbo `REPUBLICADO` de uma coluna vizinha.
