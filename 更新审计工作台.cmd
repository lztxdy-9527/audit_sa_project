@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please follow README.md to create .venv and install requirements-demo.txt.
  pause
  exit /b 2
)
".venv\Scripts\python.exe" -B scripts\update_audit_workbench.py --open
set "audit_run_exit=%errorlevel%"
if "%audit_run_exit%"=="2" (
  echo Update failed. Previous complete report is preserved. See the workbench and logs.
) else (
  echo Report completed. Review any differences and pending evidence in the workbench.
)
pause
exit /b %audit_run_exit%
