@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"

REM Default reading direction for manga (rtl or ltr)
set "DIRECTION=rtl"

REM Pick Python launcher
where py >nul 2>&1
if %errorlevel%==0 (
  set "PY_CMD=py -3"
) else (
  set "PY_CMD=python"
)

if not exist "build_shu_epub.py" (
  echo [!] build_shu_epub.py not found next to this .bat
  pause
  exit /b 1
)

echo.
echo ==================================================
echo Build EPUBs from ALL subfolders in a master folder
echo ==================================================
echo.

set /p "MASTER=Paste master folder path (e.g. D:\FoldersToEPUB) then press Enter: "

REM Strip surrounding quotes if the user pasted them
set "MASTER=%MASTER:"=%"

if "%MASTER%"=="" (
  echo [!] No path entered.
  pause
  exit /b 1
)

if not exist "%MASTER%\" (
  echo [!] Folder not found: "%MASTER%"
  pause
  exit /b 1
)

echo.
set /p "DIRIN=Direction [rtl/ltr] (press Enter for rtl): "
set "DIRIN=%DIRIN:"=%"
if not "%DIRIN%"=="" set "DIRECTION=%DIRIN%"

echo.
echo Master folder: "%MASTER%"
echo Direction: "%DIRECTION%"
echo.

REM Loop through each immediate subfolder of MASTER
for /d %%D in ("%MASTER%\*") do (
  REM Skip common output folders if they exist inside MASTER
  if /i not "%%~nxD"=="Output" if /i not "%%~nxD"=="DUPLICATES" (
    echo.
    echo === Building: "%%~nxD" ===
    %PY_CMD% "build_shu_epub.py" --direction "%DIRECTION%" "%%~fD"
  )
)

echo.
echo Done. Check the Output folder.
pause