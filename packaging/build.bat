@echo off
rem Genera el instalador de la app y el del complemento de luces (en packaging\Output).
rem Necesita: Python 3.11+ (https://www.python.org) e Inno Setup 6 (https://jrsoftware.org/isinfo.php).
setlocal
cd /d "%~dp0\.."

if not exist .venv-build (
  py -3 -m venv .venv-build || python -m venv .venv-build || goto :error
)
call .venv-build\Scripts\activate.bat || goto :error
python -m pip install --upgrade pip || goto :error
python -m pip install -e ".[audio]" pyinstaller || goto :error

python packaging\write_iss_defines.py || goto :error
pyinstaller --noconfirm --clean packaging\rkbx_practice.spec --distpath packaging\dist --workpath packaging\build\pyi || goto :error

set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
  echo No encuentro Inno Setup 6. Instalalo desde https://jrsoftware.org/isinfo.php
  goto :error
)
"%ISCC%" packaging\installer.iss || goto :error
"%ISCC%" packaging\lights_addon.iss || goto :error

echo.
echo Listo: instaladores en packaging\Output
exit /b 0

:error
echo.
echo Algo fallo; mira los mensajes de arriba.
exit /b 1
