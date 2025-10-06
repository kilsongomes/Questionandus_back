@echo off
echo ========================================
echo   INICIANDO CORRETOR DE PROVAS API
echo ========================================

echo.
echo Ativando ambiente virtual...
call venv\Scripts\activate.bat

echo.
echo Verificando variaveis de ambiente...
if not exist ".env" (
    echo.
    echo AVISO: Arquivo .env nao encontrado!
    echo Crie um arquivo .env com:
    echo OPENAI_API_KEY=sua_chave_aqui
    echo.
)

echo.
echo Iniciando servidor FastAPI...
python main.py

pause