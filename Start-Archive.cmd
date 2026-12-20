@echo off
setlocal
cd /d "%~dp0"

set "GAME=%~dp0Build\Archive\Archive.exe"
if not exist "%GAME%" (
    echo Build not found. Build the Unity project or unpack the Windows release.
    pause
    exit /b 1
)

set "HTTP_PROXY="
set "HTTPS_PROXY="
set "ALL_PROXY="
set "NO_PROXY=*"
set "PYTHONPATH="
if /i not "%~1"=="--cloud" set "ROUTERAI_API_KEY="
set "NPC_MODEL_API_KEY="
set "LANGSMITH_TRACING=false"
set "LANGCHAIN_TRACING_V2=false"
set "ARCHIVE_PYTHON=%LOCALAPPDATA%\NorthernArchive\venv\Scripts\python.exe"
if exist "%~dp0.venv\Scripts\python.exe" set "ARCHIVE_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%ARCHIVE_PYTHON%" goto setup
"%ARCHIVE_PYTHON%" -c "import fastapi,uvicorn,langchain_core,rank_bm25,httpx" >nul 2>&1
if not errorlevel 1 goto play

:setup
set "ARCHIVE_PYTHON=%~dp0.venv\Scripts\python.exe"
if exist "%ARCHIVE_PYTHON%" goto install
python -m venv .venv
if errorlevel 1 goto failed
:install
"%ARCHIVE_PYTHON%" -m pip install -r requirements.txt
if errorlevel 1 goto failed

:play
if /i "%~1"=="--cloud" goto cloud
"%ARCHIVE_PYTHON%" tools\run_local.py --game "%GAME%" %*
if errorlevel 1 goto failed
exit /b 0

:cloud
echo DeepSeek via RouterAI. Each request is billed to your account.
"%ARCHIVE_PYTHON%" tools\run_cloud.py --login
if errorlevel 1 goto failed
"%ARCHIVE_PYTHON%" tools\run_cloud.py --game "%GAME%"
if errorlevel 1 goto failed
exit /b 0

:failed
echo Archive could not start. See the message above and README.md.
pause
exit /b 1
