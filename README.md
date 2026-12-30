# MizoClick

**How to run: [HOW_TO_RUN.txt](HOW_TO_RUN.txt) · طريقة التشغيل: [كيفية_التشغيل.txt](كيفية_التشغيل.txt)**

**Voice control:** press `Ctrl+Alt+V`, say a command (Arabic by default), and it runs. You can also type commands or use the menu.

Local, offline-first Windows 10 assistant (inspired by AYO Click). Inference runs on your own machine through [Ollama](https://docs.ollama.com/api/chat). Default model: `qwen3.5:2b` (change `model` in `%APPDATA%\MizoClick\config.json`, e.g. `qwen3.5:4b` or `gemma3:4b`).

**Status: first MVP, untested on real Windows, with a real microphone and on real hardware.** Tests ran on Linux against a fake Ollama server and a fake microphone. Speech recognition was also tried on computer-generated Arabic speech, not a real voice. Widget previews in `docs/` are offscreen renders, not Windows screenshots. Microphone capture, real model speed, the mouse hook, hotkeys, selection capture, Recycle Bin and volume control need your first run.

## Voice control
- Press `Ctrl+Alt+V` (or tray icon > Voice command), speak, then pause. Press the hotkey again to finish early, or Stop to cancel. It is push-to-talk: the microphone is not listening at other times, and there is no wake word.
- Speech is recognised on your PC with [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (`small` model, CPU). Audio is not saved or uploaded. The model, about 0.5 GB, downloads once.
- Spoken "open app" and "open folder" commands run at once. Volume and mute also run at once. File changes, URLs, drafts and anything the AI model guesses still ask you to click Approve.
- Examples: `افتح المفكرة`, `افتح الحاسبة`, `افتح التنزيلات`, `اكتم الصوت`, `رجع الصوت`, `حط الصوت على خمسين`, `رتب سطح المكتب`, `لقطة شاشة`.
- The known commands above do not need Ollama. Other requests go to the local model.
- Settings in `%APPDATA%\MizoClick\config.json`: `language` (`ar` or `en`), `speech_model` (`base` is faster, `medium` is more accurate and slower), `voice_hotkey`.
- The app does not talk back.

## What it does
- Tray app. Radial menu from a hotkey (`Ctrl+Alt+Space`) or by holding mouse side button (`XButton2`). Command bar: `Ctrl+Alt+K`.
- Rewrite, Translate (AR to EN, otherwise to AR), Explain, Fix (review and corrected code, never executes it), Vision (drag a screen region), Copy. Streaming result card with Copy and Replace.
- Selected text is read without touching the clipboard (classic Edit controls and UI Automation TextPattern). If an app does not expose it, use the command bar or Vision. Password fields are skipped.
- Region screenshots show a local preview first; nothing goes to Ollama until you click "Ask local model". Model-proposed actions always need your approval.
- Command bar: exact known commands (open VS Code/Notepad/Calculator, mute, volume, organize desktop, open Desktop/Documents/Downloads) run through a **direct lane with no model**. Anything else goes to the model, which can only propose one typed tool.
- Tools: organize_desktop, open_folder, open_app (allowlist), open_url, search_files (names only), create_folder, move_file, rename_file, delete_file (Recycle Bin only), draft_email_or_message (mailto draft, never sends), set_volume, set_mute, capture_screen.

## Safety model
- The model never runs commands. No shell, no Run Code, no keystroke or click automation, no send.
- File changes, folder/app/URL opens and drafts show a confirmation dialog first; approval is a click in the host UI, single use. Files are re-checked after preview; if they changed, nothing happens.
- Paths limited to Desktop, Documents, Downloads on fixed local drives; no overwrite, no symlinks/reparse points, no OneDrive-synced folders.
- Selected text and screenshots are treated as untrusted data in prompts.
- Ollama client only talks to `127.0.0.1:11434` and refuses models not downloaded locally.
- Not included: safely isolated Run for code, wake word, spoken replies.

## Setup (first time needs internet; daily use does not)
1. Windows 10 22H2+, NVIDIA driver 551.61+ ([Ollama Windows docs](https://docs.ollama.com/windows)).
2. Install Ollama: https://ollama.com/download/windows
3. `ollama pull qwen3.5:2b` (about 3 GB, [model page](https://ollama.com/library/qwen3.5:2b))
4. Allow microphone access: Windows Settings > Privacy > Microphone > allow desktop apps. If the speech libraries fail to load, install the [Microsoft Visual C++ Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe).
5. Double-click `start_mizoclick.bat` (needs Python 3.11), or run from source by hand:
   ```
   pip install -r requirements.txt
   python run_mizoclick.py
   ```
   MizoClick checks Ollama and the model at start and tells you what is missing (tray menu: Check Ollama setup).

## Build an EXE
One command on Windows: `build_exe.bat` produces `dist\MizoClick\MizoClick.exe`. Or run the **build-windows** GitHub Actions workflow (builds on `windows-latest`, runs tests, uploads the folder as an artifact).
The EXE does **not** include Ollama or model weights: they are multi-GB, separately licensed, and updated independently. Install them once as above. The EXE is unsigned, so Windows SmartScreen may warn; it is untested until you run it.

## Tuning for a 4 GB GPU
Keep `num_ctx` 2048, one request at a time, thinking is off. Check `ollama ps` for CPU/GPU split. Measure cold vs warm with `ollama run qwen3.5:2b --verbose`. Speed on your laptop is not measured yet.

## Publishing
Source release is MIT licensed (`LICENSE`). No weights, credentials or personal config included; `config.sample.json` is the safe default.
