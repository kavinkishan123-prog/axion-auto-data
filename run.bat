@echo off
setlocal EnableExtensions EnableDelayedExpansion

:: ============================================================================
:: AXION - Git Automation System Bootstrapper (Windows 10 / 11)
:: ============================================================================

set "EXIT_CODE=0"
set "SCRIPT_DIR=%~dp0"
if "%SCRIPT_DIR:~-1%"=="\" set "SCRIPT_DIR=%SCRIPT_DIR:~0,-1%"

pushd "%SCRIPT_DIR%" >nul 2>&1
if errorlevel 1 (
    echo [ERR ] Failed to change directory to "%SCRIPT_DIR%".
    exit /b 1
)

:: Ensure standard Git install path is visible in current session if already installed
where git >nul 2>&1
if errorlevel 1 if exist "C:\Program Files\Git\cmd\git.exe" set "PATH=C:\Program Files\Git\cmd;%PATH%"

:: Detect Python 3.8+
set "PYTHON_BIN="
call :FIND_PYTHON
if defined PYTHON_BIN goto :RUN_BOOTSTRAP

:: Python missing - attempt guided installation via winget
echo [WARN] Python 3.8+ was not found in PATH.
where winget >nul 2>&1
if errorlevel 1 (
    echo [ERR ] winget is unavailable. Install Python 3.8+ from https://www.python.org/downloads/
    echo        Check "Add python.exe to PATH", then re-run run.bat.
    set "EXIT_CODE=11"
    goto :DONE
)

set "INSTALL_PY=Y"
echo %* | findstr /i "--non-interactive" >nul 2>&1
if not errorlevel 1 (
    echo [ERR ] Python 3.8+ is required in non-interactive mode.
    set "EXIT_CODE=11"
    goto :DONE
)

echo %* | findstr /i "--manual" >nul 2>&1
if not errorlevel 1 (
    set /p "INSTALL_PY=  Install Python 3.12 via winget now? [Y/n]: "
)
if /i "%INSTALL_PY%"=="N" (
    echo [ERR ] Python installation declined.
    set "EXIT_CODE=31"
    goto :DONE
)

echo [INFO] Installing Python 3.12 via winget...
winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements
if errorlevel 1 (
    echo [ERR ] Python installation failed.
    set "EXIT_CODE=31"
    goto :DONE
)

:: Refresh PATH from registry for current session
for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "[Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')" 2^>nul`) do set "PATH=%%P;%PATH%"
call :FIND_PYTHON
if not defined PYTHON_BIN (
    echo [WARN] Python installed, but a terminal restart is required to update PATH.
    set "EXIT_CODE=11"
    goto :DONE
)

:RUN_BOOTSTRAP
if not exist "%SCRIPT_DIR%\launcher\bootstrap.py" (
    echo [ERR ] Missing launcher\bootstrap.py in "%SCRIPT_DIR%".
    set "EXIT_CODE=12"
    goto :DONE
)

%PYTHON_BIN% -m launcher.bootstrap %*
set "EXIT_CODE=%ERRORLEVEL%"

:DONE
popd >nul 2>&1
exit /b %EXIT_CODE%


:: ============================================================================
:: SUBROUTINES
:: ============================================================================
:FIND_PYTHON
call :TEST_PY "python"
if not errorlevel 1 (set "PYTHON_BIN=python" & exit /b 0)
call :TEST_PY "py -3"
if not errorlevel 1 (set "PYTHON_BIN=py -3" & exit /b 0)
exit /b 1

:TEST_PY
set "CAND=%~1"
set "PY_OUT="
for /f "usebackq delims=" %%V in (`%CAND% -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2^>nul`) do set "PY_OUT=%%V"
if not defined PY_OUT exit /b 1
for /f "tokens=1,2 delims=." %%a in ("%PY_OUT%") do (
    if %%a LSS 3 exit /b 1
    if %%a EQU 3 if %%b LSS 8 exit /b 1
)
exit /b 0
