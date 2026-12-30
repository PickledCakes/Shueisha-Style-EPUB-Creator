@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"

REM Default reading direction for manga
set DIRECTION=rtl

where py >nul 2>&1
if %errorlevel%==0 (
  set PY_CMD=py -3
) else (
  set PY_CMD=python
)

if not exist "build_shu_epub.py" (
  echo [!] build_shu_epub.py not found next to this .bat
  pause
  exit /b 1
)

if "%~1"=="" (
  echo Drag one or more FOLDERS onto this .bat to build EPUBs.
  pause
  exit /b 0
)

for %%D in (%*) do (
  echo.
  echo === Building: "%%~nxD" ===
  %PY_CMD% "build_shu_epub.py" --direction "%DIRECTION%" "%%~fD"
)

echo.
echo Done. Check the Output folder.
pause
