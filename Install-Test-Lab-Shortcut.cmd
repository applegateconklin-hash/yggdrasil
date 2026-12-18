@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install_test_lab_shortcut.ps1" -ProjectRoot "%~dp0"
if errorlevel 1 pause
