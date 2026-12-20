@echo off
setlocal
cd /d "%~dp0"

set "GAME=%~dp0Build\Archive\Archive.exe"
if not exist "%GAME%" (
    echo Build not found. Build the Unity project or unpack the Windows release.
    pause
    exit /b 1
)

set "ARCHIVE_PYTHON=%~dp0.venv\Scripts\python.exe"
if exist "%ARCHIVE_PYTHON%" goto play

set "ARCHIVE_DEPS=%TEMP%\kursach2-project-tools\py"
if exist "%ARCHIVE_DEPS%\fastapi\__init__.py" (
    set "ARCHIVE_PYTHON=python"
    set "PYTHONPATH=%ARCHIVE_DEPS%"
    goto play
)

set "HTTP_PROXY="
set "HTTPS_PROXY="
set "ALL_PROXY="
set "NO_PROXY=*"
python -m venv .venv
if errorlevel 1 goto failed
"%ARCHIVE_PYTHON%" -m pip install -r requirements.txt
if errorlevel 1 goto failed

:play
"%ARCHIVE_PYTHON%" tools\run_local.py --game "%GAME%" %*
if errorlevel 1 goto failed
exit /b 0

:failed
echo Archive could not start. See the message above and README.md.
pause
exit /b 1
