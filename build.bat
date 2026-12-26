@echo off
cd /d "%~dp0"

py -m pip install -r requirements.txt || goto fail

if exist model\am\final.mdl goto build
echo Downloading the voice model (about 40 MB)...
curl -f -L -o model.zip https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip || goto fail
tar -xf model.zip || goto fail
if exist model rmdir /s /q model
ren vosk-model-small-en-us-0.15 model || goto fail
del model.zip

:build
py -m PyInstaller --noconfirm --onefile --noconsole --add-data "model;model" --add-data "default.gif;." --collect-all winrt --collect-all vosk --collect-all _sounddevice_data --name Sakura sakura.pyw || goto fail
echo.
echo Done. Your program is dist\Sakura.exe
pause
exit /b 0

:fail
echo.
echo Build FAILED. Read the error above.
pause
exit /b 1
