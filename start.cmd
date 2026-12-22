@echo off
setlocal
cd /d "%~dp0"
call conda activate hydra-underground
if errorlevel 1 exit /b 1
python -c "from importlib.util import find_spec; import sys; sys.exit(find_spec('segno') is None)"
if errorlevel 1 (
    python -m pip install -r requirements.txt
    if errorlevel 1 exit /b 1
)
if not defined HYDRA_SECRET_KEY for /f %%K in ('python -c "import secrets; print(secrets.token_hex(32))"') do set "HYDRA_SECRET_KEY=%%K"
if not defined HYDRA_BIND_HOST set "HYDRA_BIND_HOST=127.0.0.1"
if not defined ENABLE_IDOR_LAB set "ENABLE_IDOR_LAB=1"
if not defined SELLER_IDOR_FLAG set "SELLER_IDOR_FLAG=FLAG{Hydra_IDOR_Private_Intel}"
python -m flask --app app run --host "%HYDRA_BIND_HOST%" --port 5000
