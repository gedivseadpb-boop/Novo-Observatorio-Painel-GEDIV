# Regras para qualquer IA que mexer na versão única (Claude, Dot, Manus, Gemini, outras)

1. **Uma versão só.** Trabalhe sempre a partir do ZIP mais novo da pasta "VERSÃO ÚNICA" no Drive. Nunca crie cópia paralela nem pacote com nome novo fora dessa pasta.
2. **Uma mudança por vez**, com um teste que prove a mudança. Sem teste, a mudança não entra.
3. **Sem regressão.** Antes de entregar, rode:
   ```
   python3 -m unittest discover -s tests -t .
   python3 scripts/portao_sem_regressao.py
   ```
   Só entrega se o portão disser APROVADO. Se um teste que passava parar de passar, a mudança volta.
4. **Linha de base nova** (`--gravar`) só quando a Ylena aprovar a mudança, e só com zero falhas.
5. **Documentação junto.** Toda entrega acrescenta uma linha em `docs/versao-unica/MUDANCAS.md` (data, o que mudou, quem fez, resultado do portão) e atualiza `LEIA-PRIMEIRO.md` se a situação mudou.
6. **Regras da GEDIV não são decididas por IA.** Regra nova vem do Documento Único (aba Decisões) ou da Ylena. Mudança que altera a classificação muda `VERSAO_REGRAS` e precisa de teste.
7. **Entrega:** ZIP novo com o número seguinte (r5, r6...), arquivo `.sha256` ao lado, na mesma pasta do Drive, e uma linha no Histórico do Documento Único.
8. **Proibido:** subir ao GitHub, ligar automação, publicar painel, apagar arquivo, mexer em cabeçalho ou cores, ou usar serviço pago, sem o sim da Ylena.
9. A Dot e outras IAs que não rodam código devolvem a mudança como texto ou patch; quem roda o portão é a IA que tem ambiente de nuvem.
