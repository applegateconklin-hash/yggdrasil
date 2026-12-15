@echo off
setlocal
pushd "%~dp0" || exit /b 1
where.exe py.exe >nul 2>&1
if errorlevel 1 (
    python.exe -m yggdrasil.desktop --install
) else (
    py.exe -3 -m yggdrasil.desktop --install
)
set "yggdrasil_result=%errorlevel%"
popd
exit /b %yggdrasil_result%
