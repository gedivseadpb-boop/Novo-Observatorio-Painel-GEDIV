# Estudo: Progressão Funcional (PCCR) e Tempo de Serviço — 03/12/2026

Base para a leitura do robô. Fontes: leis-base no SAPL/ALPB e Portal PCCR da Paraíba (dados conferidos em 01/12/2026).

## Regras da GEDIV (palavras da responsável, 03/12/2026)
- Vertical e horizontal valem para **todos os grupos**; só o GAJ tem regra diferente: a vertical depende de vaga na classe (confirmado por ela em 03/12/2026).
- **Horizontal:** "os níveis só vão de 1 para 2" — um nível por vez (n → n+1). Salto, volta ou sem avanço = conferir.
- **Vertical:** "a pessoa pode estar no A e ir para qualquer outro, dependendo da especialização ou do curso" (A→B, A→C, C→B).
- Desistência de licença para atividade política entra como Desistência (TS-04): "o benefício mesmo é a desistência".

## Matriz de cada PCCR (classe = letra; nível = romano)
| Grupo | Classes | Níveis | Observação |
|---|---|---|---|
| AST | A–F | I–VII | vertical por capacitação/titulação, sem interstício |
| MAG | A–E | I–IX | Lei 13.258/2024; vertical por titulação |
| SSA | até A–D | I–VII | nível médio/básico: classe única I–VII |
| GAJ | A–E | I–VII | Lei 11.359/2019; vertical depende de vagas por classe; 5 anos A→B, 2 anos depois; horizontal 5 anos em cada nível |
| GPC | 4ª, 3ª, 2ª, 1ª, Especial | I–V | Lei 12.455/2022; horizontal anual; promoção vai ao nível I da classe seguinte; DOE escreve "NÍVEL 1" |
| SFT | A–E | I–VII | horizontal a cada 3 anos (Lei 14.379/2026) |
| ACI | A–G | I–VII | vertical pode subir de 1 a 4 classes conforme titulação |
| ANS, OSPB, SAT, FAP, INT, PPGG | A–E | I–VII | |
| CEHAP, DPS, SEI | A–C | I–VII | |

No código: `NIVEL_MAXIMO_POR_GRUPO` e `CLASSE_MAXIMA_POR_GRUPO` (classificador.py). Acima do último = conferir.

## Leitura do nível na foto (OCR)
Tabela em imagem: o OCR troca algarismo por letra parecida (2→Z, 1→I, 5→S). Só é desfeito quando o resultado é o nível
seguinte (n → n+1); qualquer outra leitura fica para conferir.

## Tempo de Serviço (8 tipos; LC 58/2003 e legislação anterior)
- TS-01 Anotação/Averbação de tempo: art. 94 da LC 58/2003 (contagem conforme a Constituição Federal).
- TS-02 Desaverbação: retirada de tempo averbado (inclui desaverbação de conversão de licença especial).
- TS-03 Licença para tratar de interesses particulares: art. 82, VI, e art. 89 — até 3 anos, sem remuneração e sem contagem de tempo; nova só após 5 anos.
- TS-04 Desistência dessa licença (e da licença para atividade política, art. 82, IV, e art. 87, por decisão da GEDIV).
- TS-05 Licença especial: LC 39/1985, art. 139 (6 meses após 10 anos; 3 meses por quinquênio depois); extinta pela LC 58/2003 (art. 196), com direito adquirido.
- TS-06 Conversão de licença especial em tempo de serviço (conversão em pecúnia não é TS-06).
- TS-07 Conversão de férias.
- Abono de permanência (grupo do eixo Tempo de Serviço, sem TS-08).
