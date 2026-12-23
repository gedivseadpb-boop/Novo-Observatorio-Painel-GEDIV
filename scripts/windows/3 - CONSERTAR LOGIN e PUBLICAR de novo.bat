@echo off
chcp 65001 >nul
title GEDIV - Consertar o login e PUBLICAR de novo
set "BASE=C:\GEDIV"
set "DADOS=%BASE%\dados"
set "CODIGO=%BASE%\repo-staging"
set "ZIP=%TEMP%\gediv-staging.zip"
echo.
echo  CONSERTAR O LOGIN E PUBLICAR DE NOVO.
echo  Baixa o programa com o login consertado e envia o painel outra vez.
echo  NAO feche esta janela ate aparecer "Pode fechar esta janela".
echo.
if not exist "%DADOS%\observatorio.sqlite3" (
  echo  Nao achei a base em %DADOS%. Nada foi feito.
  goto fim
)
echo  Baixando o programa consertado...
curl -L -s -f -o "%ZIP%" https://github.com/gedivseadpb-boop/Novo-Observatorio-Painel-GEDIV/archive/refs/heads/staging.zip
if errorlevel 1 (
  echo  Nao consegui baixar o programa. Verifique a internet e tente de novo.
  goto fim
)
if exist "%CODIGO%" rmdir /s /q "%CODIGO%"
mkdir "%CODIGO%"
tar -xf "%ZIP%" -C "%CODIGO%" --strip-components=1
if errorlevel 1 (
  echo  Nao consegui abrir o arquivo baixado.
  goto fim
)
call :achar_python
"%PY%" %PYARG% "%CODIGO%\scripts\manha_gediv.py" publicar --dados "%DADOS%"
:fim
echo.
echo  Pode fechar esta janela.
pause
exit /b 0

:achar_python
set "PY="
set "PYARG="
if exist "%BASE%\repo\.venv\Scripts\python.exe" set "PY=%BASE%\repo\.venv\Scripts\python.exe"
if not defined PY if exist "%BASE%\.venv\Scripts\python.exe" set "PY=%BASE%\.venv\Scripts\python.exe"
if not defined PY if exist "%BASE%\repo\venv\Scripts\python.exe" set "PY=%BASE%\repo\venv\Scripts\python.exe"
if not defined PY (where py >nul 2>nul && set "PY=py" && set "PYARG=-3")
if not defined PY set "PY=python"
exit /b 0
