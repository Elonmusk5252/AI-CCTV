@echo off
REM Builds the shareable installer bundle: release\NightWatch-v1.0.zip
REM
REM The wizard is NOT self-contained: it copies the NightWatch folder next to
REM it at install time. Both folders MUST travel together, so they are zipped
REM as a single file. Send that one zip to the customer.

setlocal
cd /d "%~dp0"

if not exist "dist\NightWatch\NightWatch.exe" (
    echo ERROR: dist\NightWatch\NightWatch.exe is missing.
    echo        Build the app first:  venv\Scripts\python.exe -m PyInstaller packaging\NightWatch.spec --noconfirm
    exit /b 1
)
if not exist "dist\NightWatchSetup\NightWatchSetup.exe" (
    echo ERROR: dist\NightWatchSetup\NightWatchSetup.exe is missing.
    echo        Build setup first:  venv\Scripts\python.exe -m PyInstaller installer\nightwatch_installer.spec --noconfirm
    exit /b 1
)

echo [1/2] Assembling release\NightWatch-v1.0 ...
if exist "release\NightWatch-v1.0" rmdir /s /q "release\NightWatch-v1.0"
mkdir "release\NightWatch-v1.0"
xcopy "dist\NightWatch" "release\NightWatch-v1.0\NightWatch" /E /I /Q /Y >nul
xcopy "dist\NightWatchSetup" "release\NightWatch-v1.0\NightWatchSetup" /E /I /Q /Y >nul
if exist "NightWatch-User-Guide.html" copy /y "NightWatch-User-Guide.html" "release\NightWatch-v1.0\" >nul

REM Sanity check: the folder that actually gets installed must be present.
if not exist "release\NightWatch-v1.0\NightWatch\NightWatch.exe" (
    echo ERROR: the app folder did not copy correctly.
    exit /b 1
)

echo [2/2] Zipping (1.3 GB, this takes a few minutes) ...
if exist "release\NightWatch-v1.0.zip" del /q "release\NightWatch-v1.0.zip"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Compress-Archive -Path 'release\NightWatch-v1.0' -DestinationPath 'release\NightWatch-v1.0.zip' -Force"

if not exist "release\NightWatch-v1.0.zip" (
    echo ERROR: zip failed.
    exit /b 1
)

echo.
echo Done.
echo   Send  : release\NightWatch-v1.0.zip
echo   They  : extract it, then run NightWatchSetup\NightWatchSetup.exe
echo            (do NOT move NightWatchSetup away from the NightWatch folder)
endlocal