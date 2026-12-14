@echo off
rem Launcher: run.bat <command> [options]   (try: run.bat --help)
rem Ventoy installation needs an Administrator terminal.
cd /d "%~dp0"
where py >nul 2>nul && (py -3 -m usb_toolkit %* & exit /b %errorlevel%)
python -m usb_toolkit %*
