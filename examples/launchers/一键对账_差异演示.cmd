@echo off
setlocal
cd /d "%~dp0..\.."
if not exist ".venv\Scripts\python.exe" (
  echo Please create .venv and install requirements-demo.txt as described in README.md.
  pause
  exit /b 2
)
".venv\Scripts\python.exe" -B scripts\prepare_local_demo.py --variant differences
if errorlevel 1 (
  echo Local synthetic input preparation failed. Existing files were preserved.
  pause
  exit /b 2
)
".venv\Scripts\python.exe" -B scripts\run_all.py --config config\run_all_local_differences.json --open --allow-differences
set "audit_run_exit=%errorlevel%"
echo Exit code: %audit_run_exit% (1 = findings preserved; 2 = technical or input failure)
pause
exit /b %audit_run_exit%
