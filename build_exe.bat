@echo off
REM One command on Windows 10: build_exe.bat  -> dist\MizoClick\MizoClick.exe
python -m venv .venv || exit /b 1
call .venv\Scripts\activate.bat || exit /b 1
python -m pip install -r requirements.txt pyinstaller==6.11.1 || exit /b 1
pyinstaller --noconfirm --clean --windowed --name MizoClick --add-data "config.sample.json;." ^
  --hidden-import send2trash.win.modern --hidden-import win32com.shell.shell --hidden-import pythoncom ^
  --hidden-import pycaw.pycaw --hidden-import comtypes.client ^
  --collect-all faster_whisper --collect-all ctranslate2 --collect-all onnxruntime ^
  --collect-all _sounddevice_data run_mizoclick.py || exit /b 1
echo Built dist\MizoClick\MizoClick.exe
