@echo off
setlocal
cd /d "%~dp0"
title Build Gait Analyzer EXE

if exist ".venv\Scripts\python.exe" goto check_existing
where py >nul 2>nul
if errorlevel 1 goto no_python
py -3.15 --version >nul 2>nul
if errorlevel 1 goto no_python
echo Creating Python 3.15 build environment...
py -3.15 -m venv .venv
if errorlevel 1 goto setup_failed
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto setup_failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto setup_failed

:install_builder
echo Installing PyInstaller...
".venv\Scripts\python.exe" -m pip install "pyinstaller>=6.21,<7"
if errorlevel 1 goto setup_failed
goto setup_model

:check_existing
".venv\Scripts\python.exe" -c "import sys; raise SystemExit(sys.version_info[:2] != (3,15))" >nul 2>nul
if errorlevel 1 goto wrong_environment
goto install_builder

:setup_model
if exist "models\pose_landmarker_lite.task" goto build
if not exist models mkdir models
echo Downloading the pose model for bundling...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-WebRequest -Uri 'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task' -OutFile 'models\pose_landmarker_lite.task'"
if errorlevel 1 goto model_failed

:build
echo Building the standalone Windows app. This can take several minutes...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed --name GaitAnalysisClinician --add-data "models\pose_landmarker_lite.task;models" --add-data "THIRD_PARTY_NOTICES.md;." --collect-all mediapipe --hidden-import mediapipe.tasks.python.vision.pose_landmarker ui.py
if errorlevel 1 goto build_failed
where ISCC.exe >nul 2>nul
if errorlevel 1 goto exe_only
ISCC.exe GaitAnalysisSetup.iss
if errorlevel 1 goto installer_failed
echo.
echo Finished: dist\GaitAnalysisClinician.exe
echo Installer: dist\installer\GaitVideoAnalyzerSetup-x64.exe
pause
exit /b 0

:exe_only
echo Built portable EXE: dist\GaitAnalysisClinician.exe
echo To create the Windows installer EXE too, install Inno Setup and run this file again.
pause
exit /b 0

:no_python
echo Install 64-bit Python 3.15 and enable the Python launcher, then run this file again.
pause
exit /b 1

:wrong_environment
echo The existing .venv is not Python 3.15. Delete .venv and run this file again.
pause
exit /b 1

:setup_failed
echo Dependency setup failed. Check Python 3.15 and your internet connection.
pause
exit /b 1

:model_failed
echo Could not download the Pose Landmarker model. Check your internet connection.
pause
exit /b 1

:build_failed
echo PyInstaller failed. Review the build output above.
pause
exit /b 1

:installer_failed
echo The portable EXE was built, but Inno Setup failed. Review the build output above.
pause
exit /b 1
