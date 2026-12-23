# O que falta para o Observatório rodar sozinho na nuvem (sem o computador da GEDIV)

Situação em 03/12/2026: a coleta do Diário Oficial, a conferência das leituras e o envio do painel rodam no
computador da GEDIV (09h04 e 14h04). Na nuvem do GitHub a coleta não funciona, porque o site do Diário Oficial
(auniao.pb.gov.br) só aceita acesso a partir do Brasil.

Para tudo rodar sem o computador, faltam 3 cadastros gratuitos, que só a responsável pode fazer (são contas em nome
dela). Nenhum deles pede cartão para o uso previsto. Depois de cada cadastro, o Claude monta e testa o resto.

## 1. Google Cloud: deixar o robô ler e gravar na pasta do Drive

1. Abra console.cloud.google.com com a conta da GEDIV.
2. Clique em "Selecionar projeto" e depois em "Novo projeto". Nome: gediv-observatorio. Clique em Criar.
3. No menu, abra "APIs e serviços" e depois "Biblioteca". Procure "Google Drive API" e clique em Ativar.
   Faça o mesmo com "Google Sheets API".
4. No menu, abra "IAM e administrador" e depois "Contas de serviço". Clique em "Criar conta de serviço".
   Nome: robo-gediv. Clique em Concluir (não precisa dar papel nenhum).
5. Clique na conta criada, abra a aba "Chaves", "Adicionar chave", "Criar nova chave", tipo JSON. Um arquivo é baixado.
6. No Google Drive, compartilhe a pasta 01.PROJETO DOE GEDIV com o e-mail da conta de serviço (termina em
   iam.gserviceaccount.com), como Editor.
7. No GitHub do projeto, abra Settings, "Secrets and variables", Actions, "New repository secret".
   Nome: GEDIV_GOOGLE_SA. Valor: cole todo o conteúdo do arquivo JSON. Clique em Add secret.
   Depois apague o arquivo JSON do computador.

## 2. Supabase: buscar os diários novos a partir do Brasil

Ainda não foi testado se o Diário Oficial aceita um servidor de São Paulo; o primeiro uso é justamente esse teste.

1. Abra supabase.com e crie uma conta (plano Free).
2. Crie um projeto. Região: South America (São Paulo). Guarde a senha do banco num lugar seguro (o Claude não precisa dela).
3. Em Project Settings, API, copie o "Project URL" e a chave "service_role".
4. No GitHub, crie dois segredos como no passo 1.7: GEDIV_SUPABASE_URL (o Project URL) e GEDIV_SUPABASE_KEY (a chave).

Alternativa sem Supabase: pedir à TI da SEAD/CODATA um computador ou servidor no Brasil para rodar o robô do GitHub
(o fluxo de coleta já aceita um executor próprio, GEDIV_RUNNER).

## 3. Cloudflare: o GitHub atualizar o painel sem o computador

1. Abra dash.cloudflare.com, clique no ícone de pessoa, "My Profile", "API Tokens", "Create Token".
2. Use o modelo "Edit Cloudflare Workers". Em Permissions, adicione também "Cloudflare Pages: Edit" e
   "Workers KV Storage: Edit". Clique em "Continue to summary" e depois em "Create Token". Copie o token.
3. No GitHub, crie os segredos CLOUDFLARE_API_TOKEN (o token) e CLOUDFLARE_ACCOUNT_ID (o "Account ID" que aparece
   na página inicial da conta, à direita).

## Depois dos 3 cadastros (trabalho do Claude)

- Fluxo do GitHub que, 2 vezes ao dia: busca os diários novos (Supabase), guarda o PDF só na pasta privada do Drive,
  lê, confere as leituras, atualiza as planilhas e envia o painel (só decisões confirmadas).
- Cópia de segurança cifrada do banco no Drive a cada execução (o banco nunca vai para o GitHub, que é público).
- Aviso no painel e na planilha quando um dia não for coletado, sem nunca tratar falta de coleta como zero.

Nada disso publica nome, matrícula, processo ou PDF no GitHub: o repositório é público.
