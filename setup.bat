@echo off
echo ========================================
echo  INSTALADOR DO CORRETOR DE PROVAS API
echo ========================================

echo.
echo 1. Criando ambiente virtual...
python -m venv venv

echo.
echo 2. Ativando ambiente virtual...
call venv\Scripts\activate.bat

echo.
echo 3. Instalando dependencias...
pip install --upgrade pip
pip install -r requirements.txt

echo.
echo 4. Verificando instalacao...
pip list

echo.
echo ========================================
echo  INSTALACAO CONCLUIDA!
echo ========================================
echo.
echo Para ativar o ambiente virtual manualmente:
echo    venv\Scripts\activate.bat
echo.
echo Para executar a API:
echo    python main.py
echo.
pause