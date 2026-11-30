# Guia de Recuperação e Backup — Observatório GEDIV

Este guia explica, em passos simples, como **proteger** os dados do Observatório contra perda ou defeito do computador e como **reinstalar e restaurar tudo** em um computador novo, sem custo.

---

## 1. O que vai no backup cifrado (`.gedivbak`)

Todo backup é protegido com criptografia **AES-256-GCM + scrypt**. Sem a frase-senha, ninguém consegue abrir o arquivo — nem mesmo quem tiver acesso à pasta do Google Drive.

Existem **dois tipos** de backup:

1. **Backup DIÁRIO (leve, `--leve`):**
   - Inclui: `observatorio.sqlite3` (base principal), `contas.sqlite3` (contas de acesso), `processos.sqlite3` (planilha diária de processos), `treino/` (PDFs com grifos e fichas), `revisao/` (planilhas de revisão) e `exportacao/` (CSVs e planilhas de dúvidas).
   - **Não** inclui a pasta `acervo/` (os PDFs brutos do Diário Oficial, que podem ser baixados de novo da fonte oficial).
   - É rápido, leve e roda na rotina diária.
2. **Backup COMPLETO (`--completo`):**
   - Inclui tudo do backup diário **mais** a pasta `acervo/` inteira (todos os PDFs originais do DOE).
   - Deve ser rodado apenas **quando você pedir** ou **no máximo uma vez por semana**.

---

## 2. Regra de ouro da frase-senha (leia antes de configurar)

- Crie uma frase-senha longa (**mínimo 16 caracteres**, de preferência 4 ou mais palavras).
- Salve a frase-senha em um arquivo de texto **FORA** de `C:\GEDIV\dados`, **FORA** da pasta do Google Drive e **FORA** do repositório `C:\GEDIV\repo`.
  - Exemplo seguro: `C:\GEDIV\chaves\backup.chave` (com permissão restrita ao seu usuário do Windows).
- **Guarde uma cópia física ou em cofre institucional** (envelope lacrado / gerenciador de senhas da chefia). Se perder a frase-senha, o backup cifrado **não pode ser aberto**.
- **Nunca** escreva nem envie a frase-senha para o GitHub, chat ou e-mail.

---

## 3. Como configurar no computador (uma única vez)

No PowerShell (troque os caminhos pelos da sua máquina):

1. Aponte a variável de ambiente para o arquivo da frase-senha:

```powershell
[Environment]::SetEnvironmentVariable("GEDIV_BACKUP_CHAVE_ARQUIVO", "C:\GEDIV\chaves\backup.chave", "User")
```

2. Aponte a variável de ambiente para a pasta sincronizada do **Google Drive para computador** (onde os `.gedivbak` serão copiados automaticamente):

```powershell
[Environment]::SetEnvironmentVariable("GEDIV_BACKUP_DRIVE_DIR", "G:\Meu Drive\GEDIV-Backups-Cifrados", "User")
```

3. *(Opcional — recomendado na primeira vez)* Ative a simulação da retenção para ver o que seria apagado antes de apagar de verdade:

```powershell
[Environment]::SetEnvironmentVariable("GEDIV_BACKUP_RETENCAO_SIMULAR", "1", "User")
```

4. *(Opcional)* Para gerar também 1 backup completo por semana automaticamente na rotina:

```powershell
[Environment]::SetEnvironmentVariable("GEDIV_BACKUP_COMPLETO_SEMANAL", "1", "User")
```

5. Feche e abra o PowerShell novamente para que as variáveis passem a valer.

---

## 4. Comandos do dia a dia e da semana

1. **Ver o tamanho estimado** do backup diário leve e do backup completo (somente leitura, não cria nada):

```powershell
python -m observatorio.operacao backup --dados C:\GEDIV\dados --estimar
```

2. **Gerar um backup diário leve agora** (com cópia para o Drive e simulação de retenção):

```powershell
python -m observatorio.operacao backup --leve --dados C:\GEDIV\dados --saida C:\GEDIV\backups --retencao --simular
```

3. **Gerar um backup completo (com `acervo/` de PDFs)** sob demanda:

```powershell
python -m observatorio.operacao backup --completo --dados C:\GEDIV\dados --saida C:\GEDIV\backups
```

4. **Conferência semanal obrigatória** (restaura o último backup em pasta temporária, confere todos os SHA-256 e integridade dos bancos, mostra as contagens e apaga a pasta temporária sem tocar em `C:\GEDIV\dados`):

```powershell
python -m observatorio.operacao verificar-backup --pasta C:\GEDIV\backups
```

*(A política de retenção mantém os últimos **14 backups diários** e os últimos **4 semanais**, só apaga arquivos `gediv-*.gedivbak` e `.sha256`, **nunca apaga o mais recente** e **não apaga nada se o último backup falhar na verificação**.)*

---

## 5. Como recuperar tudo em um computador novo (caso o PC quebre)

Siga os passos nesta ordem no computador novo:

### Etapa A — Instalar os programas gratuitos
1. Instale o **Python 3.12** (marque *"Add Python to PATH"* durante a instalação).
2. Instale o **Git para Windows**.
3. Instale o **Tesseract OCR** (com o pacote de idioma **Português — `por`**).
4. Instale o **Node.js LTS** (opcional, apenas para rodar os testes de interface `npm test`).

### Etapa B — Baixar o código do Observatório
5. Abra o PowerShell e crie a pasta `C:\GEDIV`:

```powershell
New-Item -ItemType Directory -Force -Path C:\GEDIV
```

6. Baixe o repositório oficial:

```powershell
git clone https://github.com/gedivseadpb-boop/Novo-Observatorio-Painel-GEDIV.git C:\GEDIV\repo
```

7. Entre na pasta do repositório e instale as bibliotecas Python:

```powershell
cd C:\GEDIV\repo
```

```powershell
python -m pip install -r requirements.txt
```

### Etapa C — Restaurar o último backup do Google Drive
8. Baixe do Google Drive da empresa o arquivo `.gedivbak` mais recente (e o `.sha256` dele) para `C:\GEDIV\backups\`.
9. Recrie o arquivo da frase-senha em `C:\GEDIV\chaves\backup.chave` (fora de `C:\GEDIV\dados`, fora do Drive e fora do Git) e configure a variável:

```powershell
$env:GEDIV_BACKUP_CHAVE_ARQUIVO = "C:\GEDIV\chaves\backup.chave"
```

10. Restaure o backup em uma pasta **nova e vazia** (`C:\GEDIV\dados`):

```powershell
python -m observatorio.operacao restaurar --arquivo C:\GEDIV\backups\NOME_DO_ARQUIVO.gedivbak --destino C:\GEDIV\dados
```

11. Confira se o comando respondeu `"resultado": "RESTAURADO"` com as contagens corretas de atos, decisões, processos e pastas restauradas.
    - **Nota:** se você restaurou um backup **diário leve** (sem `acervo/`), todos os bancos, revisões, grifos e planilhas voltam imediatamente; para baixar novamente os PDFs originais do DOE quando precisar, rode `coletar-intervalo`.

### Etapa D — Abrir o painel e religar a rotina automática
12. Abra o painel local e faça login (sessões antigas são encerradas automaticamente na restauração por segurança):

```powershell
python -m observatorio.web --dados C:\GEDIV\dados
```

13. Acesse `http://127.0.0.1:8000/painel/` no navegador.
14. Quando estiver tudo conferido, religue o agendamento diário (09h04 e 14h04):

```powershell
python -m observatorio.operacao agendar-windows --dados C:\GEDIV\dados --aplicar
```
