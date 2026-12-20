@echo off
setlocal
cd /d "%~dp0"
title Gait Video Analyzer setup

if exist ".venv\Scripts\python.exe" goto check_existing

where py >nul 2>nul
if errorlevel 1 goto no_python
py -3.15 --version >nul 2>nul
if errorlevel 1 goto no_python

echo First run setup: creating a local Python environment...
py -3.15 -m venv .venv
if errorlevel 1 goto setup_failed
echo Installing OpenCV and gait analysis packages. This may take a few minutes...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto setup_failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto setup_failed
goto setup_model

:launch
".venv\Scripts\python.exe" ui.py
if errorlevel 1 (
  echo.
  echo The analyzer closed with an error. Check the message above.
  pause
)
exit /b

:check_existing
".venv\Scripts\python.exe" -c "import sys; raise SystemExit(sys.version_info[:2] != (3,15))" >nul 2>nul
if errorlevel 1 goto wrong_environment
goto setup_model

:setup_model
if exist "models\pose_landmarker_lite.task" goto launch
if not exist models mkdir models
echo Downloading MediaPipe Pose Landmarker model...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-WebRequest -Uri 'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task' -OutFile 'models\pose_landmarker_lite.task'"
if errorlevel 1 goto model_failed
goto launch

:no_python
echo Python 3.15 was not found. Install 64-bit Python 3.15 and enable the Python launcher, then run this file again.
pause
exit /b 1

:wrong_environment
echo The existing .venv was created with a different Python version. Close this app, delete the .venv folder, then run this file again to create it with Python 3.15.
pause
exit /b 1

:model_failed
echo Could not download the pose model. Check your internet connection and run this file again.
pause
exit /b 1

:setup_failed
echo Setup did not finish. Check your internet connection and Python 3.15 installation, then run this file again.
pause
exit /b 1
