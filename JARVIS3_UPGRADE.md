# Jarvis 3.0 Upgrade Report

## Description

Jarvis 3.0 upgrades the assistant from a single-script voice command tool into a more complete local Windows assistant. The upgrade keeps the original desktop automation goal, but adds routing, memory, diagnostics, cancellation controls, and a clean conversation window so commands are easier to understand and debug.

## Main Improvements

- Added a command normalizer to clean and classify user instructions before planning.
- Added a route classifier that sends simple commands, chat requests, planning requests, and heavy reasoning requests to the right path.
- Added session memory for recent apps, searches, typed text, answers, clipboard text, folders, files, and screenshots.
- Added pending clarification handling for commands that need a missing folder, destination, or source path.
- Added diagnostic tracing with JSON and text logs.
- Added a separate conversation window for cleaner live interaction.
- Added optional local `Hey Jarvis` wake-word support.
- Added recovery controls for voice mode, typing mode, cancellation, and clean shutdown.
- Kept safety boundaries around protected system folders and destructive file operations.

## Changed Files

- `Jarvis3.0/jarvis_phase2.py` - main Phase 3 assistant entry point.
- `Jarvis3.0/wakeword.py` - local wake-word listener and model loading.
- `Jarvis3.0/normalizer.py` - command cleanup, intent profiling, and risk hints.
- `Jarvis3.0/classifier.py` - route selection for chat, planning, reasoning, clarification, and blocked requests.
- `Jarvis3.0/diagnostics.py` - command trace logging, failure reports, and safe redaction.
- `Jarvis3.0/conversation_window.py` - Tkinter conversation display window.
- `Jarvis3.0/Run_Jarvis_Phase3_Master.bat` - Windows launcher.
- `Jarvis3.0/requirements_phase3_master.txt` - Python dependencies.
- `Jarvis3.0/PHASE3_MASTER_README.md` - Phase 3 setup notes.
- `README.md` - repository overview and install instructions.

## Changed Folders

- `Jarvis3.0/` - new upgrade package folder.
- `Jarvis3.0/config/` - placeholder for future configuration files.
- `Jarvis3.0/data/` - placeholder for future saved assistant data.
- `Jarvis3.0/logs/` - runtime diagnostic logs folder.

Runtime-generated folders such as `.venv`, `.git`, `.agents`, `__pycache__`, and existing log output files are intentionally not published.

## Setup Notes

Install dependencies:

```bat
python -m pip install -r requirements_phase3_master.txt
```

Install default Ollama models:

```bat
ollama pull gemma3:1b
ollama pull llama3.2:3b
ollama pull qwen3:4b
```

Configure Groq transcription:

```bat
setx GROQ_API_KEY "YOUR_GROQ_KEY_HERE"
```

Run:

```bat
Run_Jarvis_Phase3_Master.bat
```
