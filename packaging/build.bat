@echo off
REM Build NightWatch into dist\NightWatch\
REM Requires: pip install pyinstaller (listed in requirements.txt, dev section)
call ..\venv\Scripts\pyinstaller.exe packaging\NightWatch.spec --noconfirm
echo.
echo Done. Run dist\NightWatch\NightWatch.exe
