@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=..\.shop-venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Create the Python environment first. See README.md
  pause
  exit /b 1
)
set "SHOP_MYSQL_PORT="
set "SHOP_ROUNDS=5"
"%PY%" -X utf8 -m pytest -q --junitxml=out/sqlite.xml --alluredir=out/sqlite-results --clean-alluredir
set "RESULT=%ERRORLEVEL%"
if exist "..\.shop-venv\node_modules\.bin\allure.cmd" (
  call "..\.shop-venv\node_modules\.bin\allure.cmd" generate out/sqlite-results --single-file --clean -o out/sqlite-report
  if errorlevel 1 exit /b 1
  echo Report: out\sqlite-report\index.html
)
if /i not "%~1"=="--no-pause" pause
exit /b %RESULT%
