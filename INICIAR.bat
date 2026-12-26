@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -m venv .venv
  if errorlevel 1 goto error
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto error
echo.
echo Tienda: http://127.0.0.1:5000/
echo Admin:  http://127.0.0.1:5000/admin
echo.
".venv\Scripts\python.exe" app.py
pause
exit /b
:error
echo No se pudo iniciar. Verifica que Python este instalado y que tengas conexion.
pause
