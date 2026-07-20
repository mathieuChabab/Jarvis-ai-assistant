# Jarvis AI Assistant

Jarvis is a free, voice-controlled Windows desktop assistant designed to run mainly on a laptop. It listens to natural spoken instructions, decides whether the request needs a quick action or deeper reasoning, and safely performs approved actions on the computer.

## Latest Upgrade: Jarvis 3.0

The repository now includes the Jarvis 3.0 upgrade package in `Jarvis3.0/`. This version builds on the Phase 2 assistant and adds stronger command routing, session memory, diagnostics, cancellation controls, a conversation window, and optional local wake-word activation.

## What Jarvis Can Do

- Listen to voice commands through a microphone.
- Transcribe speech with Groq Whisper.
- Plan and answer with local Ollama models.
- Open desktop applications and websites.
- Search Google or YouTube.
- Type text, paste clipboard content, press hotkeys, scroll, and click.
- Work with approved user folders such as Desktop, Documents, Downloads, Pictures, Music, and Videos.
- Create, read, list, find, copy, move, rename, and recycle files with safety checks.
- Keep diagnostic logs for troubleshooting.

## Changed Files And Folders

Added:

- `Jarvis3.0/jarvis_phase2.py`
- `Jarvis3.0/wakeword.py`
- `Jarvis3.0/normalizer.py`
- `Jarvis3.0/classifier.py`
- `Jarvis3.0/diagnostics.py`
- `Jarvis3.0/conversation_window.py`
- `Jarvis3.0/Run_Jarvis_Phase3_Master.bat`
- `Jarvis3.0/requirements_phase3_master.txt`
- `Jarvis3.0/PHASE3_MASTER_README.md`
- `Jarvis3.0/config/`
- `Jarvis3.0/data/`
- `Jarvis3.0/logs/`
- `JARVIS3_UPGRADE.md`

Updated:

- `README.md`

## Requirements

- Windows 10 or 11.
- Python 3.11 or newer.
- Ollama installed.
- Groq API key saved as `GROQ_API_KEY`.
- A working microphone.

Install the Python dependencies from inside `Jarvis3.0/`:

```bat
python -m pip install -r requirements_phase3_master.txt
```

Install the local Ollama models used by the default configuration:

```bat
ollama pull gemma3:1b
ollama pull llama3.2:3b
ollama pull qwen3:4b
```

Set the Groq key once:

```bat
setx GROQ_API_KEY "YOUR_GROQ_KEY_HERE"
```

Close and reopen Command Prompt after using `setx`.

## Run

Open `Jarvis3.0/` and double-click:

```bat
Run_Jarvis_Phase3_Master.bat
```

## Controls

- Say `Hey Jarvis` for wake-word activation when wake-word support is installed.
- Press `Ctrl+Shift+Space` for a voice command.
- Press `Ctrl+Shift+T` for typed command mode.
- Press `Esc` to cancel active recording, transcription, model request, or pending execution.
- Press `Ctrl+C` in the console to close Jarvis.
