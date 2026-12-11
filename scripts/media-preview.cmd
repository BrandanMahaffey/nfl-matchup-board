@echo off
setlocal EnableExtensions EnableDelayedExpansion
set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "PORT=8502"
set "URL=http://127.0.0.1:!PORT!"
set "PYTHON=%ROOT%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
  echo NFL Board is missing its Python environment. Follow the setup in README.md first.
  pause
  exit /b 1
)
curl.exe -sf --max-time 2 "!URL!/_stcore/health" >nul 2>&1
if errorlevel 1 (
  pushd "%ROOT%"
  start "NFL Board media preview" /MIN "%PYTHON%" -m streamlit run scripts/media-preview.py --server.address 127.0.0.1 --server.headless true --server.port !PORT! --browser.gatherUsageStats false
  popd
  for /L %%N in (1,1,60) do (
    curl.exe -sf --max-time 1 "!URL!/_stcore/health" >nul 2>&1
    if not errorlevel 1 goto :open
    timeout /t 1 /nobreak >nul
  )
  echo NFL Board media preview did not start. Check the preview server window for details.
  pause
  exit /b 1
)
:open
start "" "!URL!"
exit /b 0
