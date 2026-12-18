@echo off
setlocal
pushd "%~dp0" || exit /b 1
where.exe pyw.exe >nul 2>&1
if errorlevel 1 (
    where.exe pythonw.exe >nul 2>&1
    if errorlevel 1 (
        echo Python 3 with pythonw.exe is required. Install Python 3.11 or newer.
        pause
        popd
        exit /b 1
    )
    pythonw.exe tools\launch_test_lab.pyw
) else (
    pyw.exe -3 tools\launch_test_lab.pyw
)
popd
