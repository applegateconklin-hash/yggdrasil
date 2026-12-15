@echo off
setlocal
pushd "%~dp0" || exit /b 1
where.exe py.exe >nul 2>&1
if errorlevel 1 (
    python.exe -m yggdrasil --open %*
) else (
    py.exe -3 -m yggdrasil --open %*
)
set "yggdrasil_result=%errorlevel%"
popd
exit /b %yggdrasil_result%
