@echo off
chcp 65001 >nul
title GEDIV - Passo 2: PUBLICAR o painel completo
set "BASE=C:\GEDIV"
set "DADOS=%BASE%\dados"
set "CODIGO=%BASE%\repo-staging"
echo.
echo  PASSO 2 - PUBLICAR. So use depois de ver a foto do passo 1.
echo.
if not exist "%CODIGO%\scripts\manha_gediv.py" (
  echo  Rode primeiro o arquivo "1 - PREPARAR". Nada foi feito.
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
