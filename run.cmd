@echo off
setlocal DisableDelayedExpansion
set "NoDefaultCurrentDirectoryInExePath=1"
set "cached="
if exist "%~dp0private\python-nt.txt" set /p "cached="<"%~dp0private\python-nt.txt"
if not defined cached goto discover
setlocal EnableDelayedExpansion
"!cached!" -I -B -c "import sys;sys.exit(sys.version_info < (3,10))" >nul 2>&1
if errorlevel 1 goto discover
setlocal DisableDelayedExpansion
"%cached%" -I -B -X utf8 "%~dp0scripts\launch.py" %*
exit /b %errorlevel%
:discover
setlocal DisableDelayedExpansion
for %%P in (py.exe python.exe python3.exe) do (
    if not "%%~$PATH:P"=="" (
        set "exe=%%~$PATH:P"
        set "opt="
        if "%%P"=="py.exe" set "opt=-3"
        call :probe
        if not errorlevel 1 goto launch
    )
)
echo LTPM requires Python 3.10 or newer. Check py -3 or python on PATH. 1>&2
exit /b 1
:probe
"%exe%" %opt% -I -B -c "import sys;sys.exit(sys.version_info < (3,10))" >nul 2>&1
exit /b %errorlevel%
:launch
"%exe%" %opt% -I -B -X utf8 "%~dp0scripts\launch.py" %*
exit /b %errorlevel%
