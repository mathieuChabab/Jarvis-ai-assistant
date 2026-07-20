# Jarvis Phase 3 Master

This folder contains the Jarvis 3.0 upgrade package.

## Files

- `jarvis_phase2.py` - main entry point.
- `wakeword.py` - optional local Hey Jarvis wake-word listener.
- `normalizer.py` - command cleanup and intent profiling.
- `classifier.py` - command route selection.
- `diagnostics.py` - trace and failure logging.
- `conversation_window.py` - live conversation display window.
- `Run_Jarvis_Phase3_Master.bat` - one-click launcher.
- `requirements_phase3_master.txt` - Python dependencies.

## First Use

1. Open Command Prompt inside this folder.
2. Install dependencies:

```bat
python -m pip install -r requirements_phase3_master.txt
```

3. Install the local Ollama models used by the default configuration:

```bat
ollama pull gemma3:1b
ollama pull llama3.2:3b
ollama pull qwen3:4b
```

4. Keep your Groq key configured in Windows:

```bat
setx GROQ_API_KEY "YOUR_EXISTING_GROQ_KEY"
```

5. Close and reopen Command Prompt after using `setx`.
6. Double-click `Run_Jarvis_Phase3_Master.bat`.

## Controls

- `Hey Jarvis`: local wake-word activation when `openwakeword` is installed and working.
- `Ctrl+Shift+Space`: start a voice command.
- `Ctrl+Shift+T`: open the keyboard typing box.
- `Esc`: cancel active recording, Groq transcription, Ollama request, or pending execution.
- `Ctrl+C`: close Jarvis from its console.

## Notes

Runtime folders such as `.venv`, `__pycache__`, and log files should stay local and should not be committed.
