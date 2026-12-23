@echo off
chcp 65001 >nul
title GEDIV - Retrato do Observatorio (so leitura)
set "BASE=C:\GEDIV"
set "DADOS=%BASE%\dados"
set "CODIGO=%BASE%\repo-retrato"
set "ZIP=%TEMP%\gediv-retrato.zip"
echo.
echo  RETRATO DO OBSERVATORIO. So le a base: NADA e publicado nem alterado.
echo  No final abre uma imagem e uma planilha na Area de Trabalho.
echo.
if not exist "%DADOS%\observatorio.sqlite3" (
  echo  Nao achei a base em %DADOS%. Nada foi feito.
  goto fim
)
echo  Baixando o programa...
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
"%PY%" %PYARG% "%CODIGO%\scripts\retrato_gediv.py" --dados "%DADOS%"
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
