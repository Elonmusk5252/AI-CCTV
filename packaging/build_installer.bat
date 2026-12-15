@echo off
REM Build the NightWatchSetup installer wizard into dist\NightWatchSetup\
REM Output: dist\NightWatchSetup\NightWatchSetup.exe
REM Distribute it together with the app folder: dist\NightWatch\
call ..\venv\Scripts\pyinstaller.exe installer\nightwatch_installer.spec --noconfirm
echo.
echo Done. Run dist\NightWatchSetup\NightWatchSetup.exe
echo (it must sit next to the dist\NightWatch\ app folder)
