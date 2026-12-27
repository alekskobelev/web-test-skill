@echo off
setlocal
where python >nul 2>&1
if not errorlevel 1 goto run_python
where py >nul 2>&1
if not errorlevel 1 goto run_py
echo Neither python nor py was found on PATH. 1>&2
exit /b 1

:run_python
python -B "%~dp0pw.py" %*
exit /b %ERRORLEVEL%

:run_py
py -3 -B "%~dp0pw.py" %*
exit /b %ERRORLEVEL%
