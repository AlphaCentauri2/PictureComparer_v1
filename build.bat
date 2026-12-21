@echo off
rem Baut die Windows-EXEs (64-bit) im Ordner dist\
cd /d "%~dp0"
py -m pip install -r requirements.txt pyinstaller
py -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name BildDuplikatFinder ^
    --collect-submodules dupfinder ^
    main.py
echo.
echo Fertig: dist\BildDuplikatFinder.exe
pause
