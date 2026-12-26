@echo off
cd /d "%~dp0"
echo [1/2] Bien dich resources.qrc -> resources_rc.py ...
python -m PyQt5.pyrcc_main resources.qrc -o resources_rc.py
if errorlevel 1 pause & exit /b 1

echo [2/2] Bien dich smart_gas_monitor.ui -> ui_smart_gas_monitor.py ...
python -m PyQt5.uic.pyuic -x smart_gas_monitor.ui -o ui_smart_gas_monitor.py
if errorlevel 1 pause & exit /b 1

echo Hoan tat! Ban co the chay run_app.bat hoac python main.py
pause
