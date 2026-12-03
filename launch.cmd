@echo off
rem The menu of launcher.py: install the hook into a game, change the settings and start the AI server.
where py >nul 2>nul
if %errorlevel%==0 (py -3 "%~dp0launcher.py") else (python "%~dp0launcher.py")
rem a double-clicked window closes at once: keep an error on the screen
if errorlevel 1 pause
