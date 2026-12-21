@echo off
setlocal

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "INSTALL_ROOT=%%~fI"

if defined LEAFCUTTER_PYTHON (
    set "PY=%LEAFCUTTER_PYTHON%"
) else (
    set "PY=python"
)

"%PY%" -I -B -X utf8 -c "import sys; from pathlib import Path; install_root = Path(sys.argv[1]); sys.path.insert(0, str(install_root)); from kernel.standalone_agent.cli import main; sys.exit(main(sys.argv[2:], install_root=install_root))" "%INSTALL_ROOT%" %*

exit /b %ERRORLEVEL%
