from __future__ import annotations

# Phase 3 recovery-controls build marker
BUILD_ID = "2026-07-20-PHASE3-PENDING-CLARIFICATION-FIX-12"
# DOWNLOAD_MARKER: JARVIS_PHASE3_PENDING_CLARIFICATION_FIX_12

import importlib.util
import json
import os
import queue
import re
import difflib
import shutil
import subprocess
import tempfile
import threading
import time
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlparse

import keyboard
import numpy as np
import pyautogui
import pyperclip
import pyttsx3
import requests
import sounddevice as sd
from scipy.io.wavfile import write as write_wav
from send2trash import send2trash
from wakeword import WakeWordListener, parse_input_device
from normalizer import CommandProfile, distill_command
from classifier import Route, RouteDecision, classify_command, format_routing_report

CHAT_MODEL = os.environ.get("JARVIS_CHAT_MODEL", "gemma3:1b")
FAST_MODEL = os.environ.get("JARVIS_FAST_MODEL", "llama3.2:3b")
REASONING_MODEL = os.environ.get("JARVIS_REASONING_MODEL", "qwen3:4b")
OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
OLLAMA_TAGS_URL = "http://127.0.0.1:11434/api/tags"
CHAT_TIMEOUT_SECONDS = 30
PLANNER_TIMEOUT_SECONDS = 90
REASONING_TIMEOUT_SECONDS = 120

WAKEWORD_ENABLED = (
    os.environ.get("JARVIS_WAKEWORD_ENABLED", "1").strip().lower()
    not in {"0", "false", "no", "off"}
)
WAKEWORD_THRESHOLD = float(
    os.environ.get("JARVIS_WAKEWORD_THRESHOLD", "0.50")
)
WAKEWORD_VAD_THRESHOLD = float(
    os.environ.get("JARVIS_WAKEWORD_VAD_THRESHOLD", "0")
)
WAKEWORD_INPUT_DEVICE = parse_input_device(
    os.environ.get("JARVIS_MIC_DEVICE")
)

GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_MODEL = "whisper-large-v3"

SAMPLE_RATE = 16_000
MAX_RECORD_SECONDS = 10
SILENCE_SECONDS = 0.75
VOICE_THRESHOLD = 450
MAX_FILE_READ_CHARS = 12_000
MAX_TYPE_CHARS = 4_000
MAX_PLAN_STEPS = 5
VOICE_HOTKEY = "ctrl+shift+space"
TYPING_HOTKEY = "ctrl+shift+t"
CANCEL_HOTKEY = "esc"
CONFIRM_HOTKEY = VOICE_HOTKEY

HOME = Path.home().resolve()
DEFAULT_APPROVED_ROOTS = [
    HOME / "Desktop",
    HOME / "Documents",
    HOME / "Downloads",
    HOME / "Pictures",
    HOME / "Music",
    HOME / "Videos",
]

EXTRA_ROOTS = [
    Path(item).expanduser()
    for item in os.environ.get("JARVIS_EXTRA_ROOTS", "").split(";")
    if item.strip()
]
APPROVED_ROOTS = [p.resolve() for p in DEFAULT_APPROVED_ROOTS + EXTRA_ROOTS]

PROTECTED_PATHS = {
    Path(os.environ.get("WINDIR", r"C:\Windows")).resolve(),
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")).resolve(),
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")).resolve(),
}

APPLICATIONS = {
    "chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "edge": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "paint": "mspaint.exe",
    "file explorer": "explorer.exe",
    "explorer": "explorer.exe",
    "powershell": "powershell.exe",
    "command prompt": "cmd.exe",
    "cmd": "cmd.exe",
    "photoshop": r"C:\Program Files\Adobe\Adobe Photoshop 2025\Photoshop.exe",
    "visual studio code": r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe",
    "vs code": r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe",
}

ALLOWED_ACTIONS = {
    "respond", "exit", "open_app", "open_url", "web_search", "youtube_search", "continue_answer",
    "type_text", "hotkey", "press_key", "copy_text", "paste_clipboard",
    "scroll", "move_mouse", "click", "double_click", "screenshot",
    "create_folder", "create_file", "read_file", "list_files", "find_files",
    "copy_file", "move_file", "rename_file", "delete_to_recycle_bin",
    "open_path", "file_info",
}

RISKY_ACTIONS = {
    "click", "double_click", "move_file", "rename_file",
    "delete_to_recycle_bin", "create_file", "copy_file",
}

PLANNER_PROMPT = r"""
You are the planning component of a local Windows assistant. Return exactly one JSON object.
No markdown and no commentary outside JSON.

Schema:
{
  "confidence": 0.0,
  "response": "brief spoken response",
  "steps": [
    {"action": "allowed_action", "arguments": {}}
  ]
}

Allowed actions and arguments:
- respond: {"text": string}
- exit: {}
- open_app: {"app": string}
- open_url: {"url": "https://..."}
- web_search: {"query": string}
- youtube_search: {"query": string}
- type_text: {"text": string}
- hotkey: {"keys": [string]}
- press_key: {"key": string, "presses": integer}
- copy_text: {"text": string}
- paste_clipboard: {}
- scroll: {"amount": integer}
- move_mouse: {"x": integer, "y": integer, "duration": number}
- click: {"x": integer|null, "y": integer|null, "button": "left|right|middle"}
- double_click: {"x": integer|null, "y": integer|null, "button": "left|right"}
- screenshot: {"path": string}
- create_folder: {"path": string}
- create_file: {"path": string, "content": string, "overwrite": boolean}
- read_file: {"path": string}
- list_files: {"path": string}
- find_files: {"path": string, "pattern": string}
- copy_file: {"source": string, "destination": string, "overwrite": boolean}
- move_file: {"source": string, "destination": string, "overwrite": boolean}
- rename_file: {"path": string, "new_name": string}
- delete_to_recycle_bin: {"path": string}
- open_path: {"path": string}
- file_info: {"path": string}

Safety rules:
- Use at most 5 steps.
- Never output shell, PowerShell, cmd, Python, registry, installation, password, payment,
  email sending, posting, uploading, purchasing, or security-bypass instructions.
- File paths must be within Desktop, Documents, Downloads, Pictures, Music, Videos,
  or another user-approved root.
- Deletion means Recycle Bin only, never permanent deletion.
- Do not guess missing filenames, paths, coordinates, text, or destinations.
- If ambiguous or unsafe, return confidence below 0.75 and only a respond step asking for a clearer command.
- Keep plans literal. Do not invent implied actions.
"""

CHAT_PROMPT = r"""
You are Jarvis, a local Windows assistant. Answer conversational requests directly and briefly.
Do not claim to perform desktop actions, file operations, web browsing, purchases, messages, or system changes.
If the user asks for a desktop action, tell them to phrase it as a command.
"""


REASONING_PROMPT = r"""
You are Jarvis's local reasoning model.
Answer the user's request directly. Do not return JSON.
For organization, comparison, coding, document-analysis, or planning requests:
- provide the requested explanation, plan, comparison method, or code;
- obey all negative constraints such as do not move, delete, open, modify, or execute;
- do not claim that you accessed files or performed desktop actions;
- clearly state when actual file contents or paths would be required.
Keep the answer useful but reasonably concise.
"""

speaker = pyttsx3.init()
speaker.setProperty("rate", 185)
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.15


class UnclearCommandError(Exception):
    pass


class UnsafePlanError(Exception):
    pass


class CommandCancelled(Exception):
    pass


ACTIVATION_QUEUE: queue.Queue[str] = queue.Queue()
CANCEL_EVENT = threading.Event()
BUSY_EVENT = threading.Event()
WAKEWORD_LISTENER: WakeWordListener | None = None


@dataclass
class ExecutionContext:
    confirmed: bool = False


@dataclass
class PendingClarification:
    kind: str
    original_command: str
    missing_field: str
    data: dict[str, Any] = field(default_factory=dict)
    constraints: tuple[str, ...] = ()


@dataclass
class SessionMemory:
    last_app: str | None = None
    last_search: str | None = None
    last_search_engine: str | None = None
    last_typed_text: str | None = None
    last_file: str | None = None
    last_folder: str | None = None
    last_screenshot: str | None = None
    last_answer: str | None = None
    clipboard_text: str | None = None
    last_reference_type: str | None = None
    last_reference_value: str | None = None
    pending_clarification: PendingClarification | None = None


SESSION = SessionMemory()


def set_pending_clarification(
    *,
    kind: str,
    original_command: str,
    missing_field: str,
    data: dict[str, Any],
    constraints: tuple[str, ...] = (),
) -> None:
    SESSION.pending_clarification = PendingClarification(
        kind=kind,
        original_command=original_command,
        missing_field=missing_field,
        data=dict(data),
        constraints=tuple(constraints),
    )
    print(
        f"[Pending clarification] {kind}: "
        f"waiting for {missing_field}"
    )


def clear_pending_clarification() -> None:
    if SESSION.pending_clarification is not None:
        print("[Pending clarification] cleared")
    SESSION.pending_clarification = None


def normalize_folder_reply(reply: str) -> str | None:
    raw = reply.strip().strip('"').rstrip(".!?")
    lower = re.sub(r"\s+", " ", raw.lower()).strip()

    prefixes = (
        "the file is in ",
        "it is in ",
        "it's in ",
        "it is on ",
        "it's on ",
        "use ",
        "from ",
        "in ",
        "on ",
        "the ",
    )

    changed = True
    while changed:
        changed = False
        for prefix in prefixes:
            if lower.startswith(prefix):
                raw = raw[len(prefix):].strip()
                lower = lower[len(prefix):].strip()
                changed = True
                break

    if lower.endswith(" folder"):
        raw = raw[:-7].strip()
        lower = lower[:-7].strip()

    aliases = {
        "desktop": "Desktop",
        "documents": "Documents",
        "document": "Documents",
        "downloads": "Downloads",
        "download": "Downloads",
        "pictures": "Pictures",
        "music": "Music",
        "videos": "Videos",
    }

    if lower in aliases:
        return aliases[lower]

    first = re.split(r"[\\/]", lower, maxsplit=1)[0]
    if first in aliases:
        canonical_first = aliases[first]
        remainder = raw[len(first):].lstrip("\\/")
        return (
            f"{canonical_first}/{remainder}"
            if remainder
            else canonical_first
        )

    expanded = Path(os.path.expandvars(raw)).expanduser()
    if expanded.is_absolute():
        try:
            return str(resolve_safe_path(str(expanded)))
        except (PermissionError, ValueError):
            return None

    return None


def normalize_destination_reply(reply: str) -> str | None:
    folder = normalize_folder_reply(reply)
    if folder:
        return folder

    raw = reply.strip().strip('"').rstrip(".!?")
    lower = raw.lower()

    if lower.startswith(
        (
            "desktop/",
            "desktop\\",
            "documents/",
            "documents\\",
            "downloads/",
            "downloads\\",
            "pictures/",
            "pictures\\",
            "music/",
            "music\\",
            "videos/",
            "videos\\",
        )
    ):
        return raw

    expanded = Path(os.path.expandvars(raw)).expanduser()
    if expanded.is_absolute():
        try:
            return str(resolve_safe_path(str(expanded)))
        except (PermissionError, ValueError):
            return None

    return None


def destination_for_file(
    destination_text: str,
    source_name: str,
) -> Path:
    destination = resolve_safe_path(destination_text)
    if destination.suffix == "":
        destination = destination / Path(source_name).name
    return destination.resolve(strict=False)


def pending_move_plan(
    pending: PendingClarification,
) -> dict[str, Any]:
    source_name = str(pending.data.get("source", "")).strip()
    source_folder = str(pending.data.get("source_folder", "")).strip()
    destination_text = str(pending.data.get("destination", "")).strip()

    if not source_name or not source_folder or not destination_text:
        raise RuntimeError("The pending move request is incomplete.")

    source = resolve_safe_path(
        f"{source_folder}/{Path(source_name).name}",
        must_exist=True,
    )
    destination = destination_for_file(
        destination_text,
        source.name,
    )

    overwrite = "do_not_overwrite" not in pending.constraints
    if destination.exists() and not overwrite:
        pending.missing_field = "destination"
        pending.data["destination"] = ""
        raise UnclearCommandError(
            f"{destination.name} already exists there. "
            "Tell me another destination folder, or say cancel."
        )

    clear_pending_clarification()
    return {
        "confidence": 1.0,
        "response": (
            f"Moving {source.name} from {source.parent.name} "
            f"to {destination.parent.name}."
        ),
        "steps": [
            {
                "action": "move_file",
                "arguments": {
                    "source": str(source),
                    "destination": str(destination),
                    "overwrite": overwrite,
                },
            }
        ],
    }


def pending_save_plan(
    pending: PendingClarification,
) -> dict[str, Any]:
    app = str(pending.data.get("app", "")).strip()
    typed_text = str(pending.data.get("text", ""))
    filename = str(pending.data.get("destination", "")).strip()
    folder_text = str(pending.data.get("folder", "")).strip()

    if not app or not filename or not folder_text:
        raise RuntimeError("The pending save request is incomplete.")

    folder_or_path = resolve_safe_path(folder_text)
    target = (
        folder_or_path
        if folder_or_path.suffix
        else folder_or_path / Path(filename).name
    )
    target = target.resolve(strict=False)

    if target.exists():
        pending.missing_field = "save_folder"
        pending.data["folder"] = ""
        raise UnclearCommandError(
            f"{target.name} already exists there. "
            "Tell me another folder or filename, or say cancel."
        )

    clear_pending_clarification()
    return {
        "confidence": 1.0,
        "response": f"Creating and saving {target.name}.",
        "steps": [
            {"action": "open_app", "arguments": {"app": app}},
            {"action": "type_text", "arguments": {"text": typed_text}},
            {"action": "hotkey", "arguments": {"keys": ["ctrl", "s"]}},
            {"action": "type_text", "arguments": {"text": str(target)}},
            {"action": "press_key", "arguments": {"key": "enter", "presses": 1}},
        ],
    }


def resolve_pending_clarification(
    command: str,
) -> dict[str, Any] | None:
    pending = SESSION.pending_clarification
    if pending is None:
        return None

    raw = command.strip().rstrip(".!?")
    lower = re.sub(r"\s+", " ", raw.lower()).strip()

    if lower in {
        "cancel",
        "cancel that",
        "never mind",
        "nevermind",
        "stop",
        "forget it",
    }:
        clear_pending_clarification()
        return {
            "confidence": 1.0,
            "response": "Cancelled the unfinished request.",
            "steps": [
                {
                    "action": "respond",
                    "arguments": {
                        "text": "Cancelled the unfinished request."
                    },
                }
            ],
        }

    if pending.kind == "move_file":
        if pending.missing_field == "source_folder":
            folder = normalize_folder_reply(raw)
            if not folder:
                raise UnclearCommandError(
                    "Tell me the folder containing the file, "
                    "such as Downloads, Desktop, or Documents. "
                    "You can also say cancel."
                )

            pending.data["source_folder"] = folder
            source_name = str(pending.data.get("source", "")).strip()

            try:
                resolve_safe_path(
                    f"{folder}/{Path(source_name).name}",
                    must_exist=True,
                )
            except FileNotFoundError:
                pending.data["source_folder"] = ""
                raise UnclearCommandError(
                    f"I could not find {source_name} in {folder}. "
                    "Tell me another folder, or say cancel."
                )

            if not str(pending.data.get("destination", "")).strip():
                pending.missing_field = "destination"
                raise UnclearCommandError(
                    "Where should I move it? "
                    "For example, say Documents."
                )

            return pending_move_plan(pending)

        if pending.missing_field == "destination":
            destination = normalize_destination_reply(raw)
            if not destination:
                raise UnclearCommandError(
                    "Tell me the destination folder, "
                    "such as Documents, Desktop, or Downloads. "
                    "You can also say cancel."
                )

            pending.data["destination"] = destination

            if not str(pending.data.get("source_folder", "")).strip():
                pending.missing_field = "source_folder"
                raise UnclearCommandError(
                    "Which folder contains the file?"
                )

            return pending_move_plan(pending)

    if pending.kind == "save_file":
        destination = normalize_destination_reply(raw)
        if not destination:
            raise UnclearCommandError(
                "Tell me where to save the file, "
                "such as Desktop or Documents. "
                "You can also say cancel."
            )

        pending.data["folder"] = destination
        return pending_save_plan(pending)

    clear_pending_clarification()
    raise UnclearCommandError(
        "The unfinished request could not be resumed. "
        "Please state the full command again."
    )


def trim_memory_text(value: Any, limit: int = MAX_TYPE_CHARS) -> str:
    return str(value).strip()[:limit]


def set_reference(reference_type: str, value: Any) -> None:
    clean = trim_memory_text(value)
    if not clean:
        return
    SESSION.last_reference_type = reference_type
    SESSION.last_reference_value = clean


def remember_app(app: str) -> None:
    clean = app.strip()
    if clean:
        SESSION.last_app = clean
        set_reference("app", clean)
        print(f"[Memory] last app: {clean}")


def remember_search(query: str, engine: str) -> None:
    clean = query.strip()
    if clean:
        SESSION.last_search = clean
        SESSION.last_search_engine = engine
        set_reference("search", clean)
        print(f"[Memory] last search: {clean} ({engine})")


def remember_typed_text(value: str) -> None:
    clean = trim_memory_text(value)
    if clean:
        SESSION.last_typed_text = clean
        set_reference("text", clean)
        print("[Memory] remembered typed text")


def remember_answer(value: str) -> None:
    clean = trim_memory_text(value)
    if clean:
        SESSION.last_answer = clean
        set_reference("answer", clean)
        print("[Memory] remembered last answer")


def remember_path(path: Path, *, screenshot: bool = False) -> None:
    resolved = path.resolve(strict=False)
    if resolved.is_dir():
        SESSION.last_folder = str(resolved)
    else:
        SESSION.last_file = str(resolved)
        SESSION.last_folder = str(resolved.parent)

    if screenshot:
        SESSION.last_screenshot = str(resolved)

    set_reference("path", str(resolved))
    label = "screenshot" if screenshot else ("folder" if resolved.is_dir() else "file")
    print(f"[Memory] last {label}: {resolved}")


def forget_path(path: Path) -> None:
    target = str(path.resolve(strict=False))
    if SESSION.last_file == target:
        SESSION.last_file = None
    if SESSION.last_folder == target:
        SESSION.last_folder = None
    if SESSION.last_screenshot == target:
        SESSION.last_screenshot = None
    if SESSION.last_reference_type == "path" and SESSION.last_reference_value == target:
        SESSION.last_reference_type = None
        SESSION.last_reference_value = None


def refresh_clipboard_memory() -> None:
    try:
        value = pyperclip.paste()
    except Exception:
        return
    if not isinstance(value, str):
        return
    clean = trim_memory_text(value)
    if clean:
        SESSION.clipboard_text = clean


def resolve_text_reference() -> str | None:
    if (
        SESSION.last_reference_type in {"text", "answer", "clipboard", "search"}
        and SESSION.last_reference_value
    ):
        return SESSION.last_reference_value

    return (
        SESSION.last_answer
        or SESSION.last_typed_text
        or SESSION.last_search
        or SESSION.clipboard_text
    )


def resolve_open_reference() -> tuple[str, str] | None:
    if SESSION.last_reference_type == "path" and SESSION.last_reference_value:
        return "open_path", SESSION.last_reference_value
    if SESSION.last_reference_type == "app" and SESSION.last_reference_value:
        return "open_app", SESSION.last_reference_value

    for path_value in (
        SESSION.last_screenshot,
        SESSION.last_file,
        SESSION.last_folder,
    ):
        if path_value:
            return "open_path", path_value

    if SESSION.last_app:
        return "open_app", SESSION.last_app

    return None


def session_context_plan(command: str) -> dict[str, Any] | None:
    raw = command.strip().rstrip(".!?")
    text = re.sub(r"\s+", " ", raw.lower()).strip()

    if text in {"type that", "type it", "write that", "write it"}:
        remembered = resolve_text_reference()
        if not remembered:
            raise UnclearCommandError(
                "I do not have any recent text to type yet."
            )
        return {
            "confidence": 1.0,
            "response": "Typing the remembered text.",
            "steps": [
                {"action": "type_text", "arguments": {"text": remembered}}
            ],
        }

    if text in {
        "type the clipboard",
        "type clipboard",
        "paste the clipboard",
        "paste clipboard",
    }:
        refresh_clipboard_memory()
        if not SESSION.clipboard_text:
            raise UnclearCommandError("The clipboard does not contain text.")
        return {
            "confidence": 1.0,
            "response": "Typing the clipboard text.",
            "steps": [
                {
                    "action": "type_text",
                    "arguments": {"text": SESSION.clipboard_text},
                }
            ],
        }

    if text in {
        "open the screenshot",
        "open screenshot",
        "open last screenshot",
        "open the last screenshot",
        "show the screenshot",
        "show last screenshot",
    }:
        if not SESSION.last_screenshot:
            raise UnclearCommandError(
                "I have not taken a screenshot in this session yet."
            )
        return {
            "confidence": 1.0,
            "response": "Opening the last screenshot.",
            "steps": [
                {
                    "action": "open_path",
                    "arguments": {"path": SESSION.last_screenshot},
                }
            ],
        }

    if text in {
        "open it",
        "open that",
        "open the last thing",
        "open last thing",
    }:
        reference = resolve_open_reference()
        if reference is None:
            raise UnclearCommandError(
                "I do not have a recent application, file, folder, or screenshot to open."
            )
        action, value = reference
        argument_name = "app" if action == "open_app" else "path"
        return {
            "confidence": 1.0,
            "response": "Opening the remembered item.",
            "steps": [
                {"action": action, "arguments": {argument_name: value}}
            ],
        }

    if text in {
        "open the last folder",
        "open last folder",
        "open that folder",
    }:
        if not SESSION.last_folder:
            raise UnclearCommandError(
                "I do not have a recent folder to open."
            )
        return {
            "confidence": 1.0,
            "response": "Opening the last folder.",
            "steps": [
                {
                    "action": "open_path",
                    "arguments": {"path": SESSION.last_folder},
                }
            ],
        }

    if text in {
        "search the same thing",
        "search that again",
        "repeat the search",
    }:
        if not SESSION.last_search:
            raise UnclearCommandError(
                "I do not have a previous search in this session."
            )
        return {
            "confidence": 1.0,
            "response": f"Searching again for {SESSION.last_search}.",
            "steps": [
                {
                    "action": "web_search",
                    "arguments": {"query": SESSION.last_search},
                }
            ],
        }

    if text in {
        "search the same thing on youtube",
        "search that on youtube",
        "search it on youtube",
        "youtube the same thing",
    }:
        if not SESSION.last_search:
            raise UnclearCommandError(
                "I do not have a previous search in this session."
            )
        return {
            "confidence": 1.0,
            "response": f"Searching YouTube for {SESSION.last_search}.",
            "steps": [
                {
                    "action": "youtube_search",
                    "arguments": {"query": SESSION.last_search},
                }
            ],
        }

    if text in {
        "continue",
        "continue that",
        "continue the answer",
        "keep going",
    }:
        if not SESSION.last_answer:
            raise UnclearCommandError(
                "I do not have a previous answer to continue."
            )
        return {
            "confidence": 1.0,
            "response": "",
            "steps": [
                {
                    "action": "continue_answer",
                    "arguments": {"previous": SESSION.last_answer},
                }
            ],
        }

    if text in {
        "show clipboard",
        "show the clipboard",
        "what is in the clipboard",
        "what's in the clipboard",
    }:
        refresh_clipboard_memory()
        if not SESSION.clipboard_text:
            raise UnclearCommandError("The clipboard does not contain text.")
        return {
            "confidence": 1.0,
            "response": SESSION.clipboard_text,
            "steps": [
                {
                    "action": "respond",
                    "arguments": {"text": SESSION.clipboard_text},
                }
            ],
        }

    return None


def speak(text: str) -> None:
    text = str(text).strip()
    if not text:
        return
    print(f"Jarvis: {text}")
    if CANCEL_EVENT.is_set():
        return
    speaker.say(text)
    speaker.runAndWait()


def cancel_active_command() -> None:
    if not BUSY_EVENT.is_set():
        return
    CANCEL_EVENT.set()
    try:
        speaker.stop()
    except Exception:
        pass
    print("\n[CANCELLED] Active Jarvis request stopped. Ready for another command.")


def pause_wakeword_listener() -> None:
    listener = WAKEWORD_LISTENER
    if listener is not None:
        listener.pause()


def resume_wakeword_listener() -> None:
    listener = WAKEWORD_LISTENER
    if listener is not None and WAKEWORD_ENABLED:
        listener.resume()


def request_voice_mode() -> None:
    if not BUSY_EVENT.is_set():
        pause_wakeword_listener()
        ACTIVATION_QUEUE.put("voice")


def request_typing_mode() -> None:
    if not BUSY_EVENT.is_set():
        pause_wakeword_listener()
        ACTIVATION_QUEUE.put("typing")


def request_wakeword_mode() -> None:
    if not BUSY_EVENT.is_set():
        ACTIVATION_QUEUE.put("wakeword")


def play_activation_tone() -> None:
    try:
        import winsound
        winsound.Beep(1050, 130)
    except Exception:
        print("", end="", flush=True)


def check_cancelled() -> None:
    if CANCEL_EVENT.is_set():
        raise CommandCancelled


def run_cancellable(function, *args, **kwargs):
    result_queue: queue.Queue[tuple[str, Any]] = queue.Queue(maxsize=1)

    def worker() -> None:
        try:
            result_queue.put(("result", function(*args, **kwargs)))
        except BaseException as exc:
            result_queue.put(("error", exc))

    threading.Thread(target=worker, daemon=True).start()

    while True:
        check_cancelled()
        try:
            kind, value = result_queue.get(timeout=0.05)
        except queue.Empty:
            continue
        if kind == "error":
            raise value
        return value


def get_typed_command() -> str | None:
    check_cancelled()
    try:
        import tkinter as tk
        from tkinter import simpledialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        command = simpledialog.askstring(
            "Jarvis Typing Mode",
            "Type your command, then press Enter.\nPress Cancel or Esc to close.",
            parent=root,
        )
        root.destroy()
    except Exception:
        print("\nTyping mode. Enter a command, or leave it blank to cancel:")
        command = input("> ")

    if command is None or not command.strip():
        return None
    command = command.strip()
    print(f"You typed: {command}")
    return command


def record_command() -> Path:
    print("Listening... Speak now.")
    block_seconds = 0.1
    block_size = int(SAMPLE_RATE * block_seconds)
    max_blocks = int(MAX_RECORD_SECONDS / block_seconds)
    silence_blocks_needed = int(SILENCE_SECONDS / block_seconds)
    chunks: list[np.ndarray] = []
    speech_started = False
    silent_blocks = 0

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=block_size) as stream:
        for _ in range(max_blocks):
            check_cancelled()
            block, _ = stream.read(block_size)
            chunks.append(block.copy())
            level = float(np.sqrt(np.mean(block.astype(np.float32) ** 2)))
            if level >= VOICE_THRESHOLD:
                speech_started = True
                silent_blocks = 0
            elif speech_started:
                silent_blocks += 1
                if silent_blocks >= silence_blocks_needed:
                    break

    if not chunks:
        raise RuntimeError("No audio was recorded.")
    audio = np.concatenate(chunks, axis=0)
    path = Path(tempfile.gettempdir()) / "jarvis_command.wav"
    write_wav(path, SAMPLE_RATE, audio)
    return path


def transcribe(path: Path) -> str:
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not configured.")
    try:
        def send_transcription_request():
            with path.open("rb") as audio_file:
                return requests.post(
                    GROQ_URL,
                    headers={"Authorization": f"Bearer {api_key}"},
                    files={"file": (path.name, audio_file, "audio/wav")},
                    data={
                        "model": GROQ_MODEL,
                        "language": "en",
                        "temperature": "0",
                        "prompt": (
                            "A literal Windows Jarvis command. Preserve filenames, folder names, "
                            "application names, keyboard keys, numbers, and punctuation exactly."
                        ),
                    },
                    timeout=20,
                )

        response = run_cancellable(send_transcription_request)
    except requests.Timeout as exc:
        raise RuntimeError("Voice recognition timed out. Please try again.") from exc
    except requests.ConnectionError as exc:
        raise RuntimeError("There is no internet connection for voice recognition.") from exc

    if response.status_code == 401:
        raise RuntimeError("The Groq API key is invalid.")
    if response.status_code == 429:
        raise RuntimeError("The free Groq limit is temporarily reached. No charge was made.")
    response.raise_for_status()
    text = str(response.json().get("text", "")).strip()
    print(f"You: {text}")
    return text


def normalize_user_path(path_text: str) -> Path:
    raw = os.path.expandvars(path_text.strip().strip('"'))
    aliases = {
        "desktop": HOME / "Desktop",
        "documents": HOME / "Documents",
        "downloads": HOME / "Downloads",
        "pictures": HOME / "Pictures",
        "music": HOME / "Music",
        "videos": HOME / "Videos",
    }
    unix = raw.replace("\\", "/")
    first, *rest = unix.split("/", 1)
    if first.lower() in aliases:
        target = aliases[first.lower()] / (rest[0] if rest else "")
    else:
        target = Path(raw).expanduser()
        if not target.is_absolute():
            raise PermissionError("Use an approved folder name or an absolute approved path.")
    return target.resolve(strict=False)


def is_within(child: Path, parent: Path) -> bool:
    return child == parent or parent in child.parents


def resolve_safe_path(path_text: str, *, must_exist: bool = False) -> Path:
    target = normalize_user_path(path_text)
    if not any(is_within(target, root) for root in APPROVED_ROOTS):
        raise PermissionError("That path is outside Jarvis's approved folders.")
    if any(is_within(target, protected) for protected in PROTECTED_PATHS):
        raise PermissionError("That protected Windows location is blocked.")
    if must_exist and not target.exists():
        raise FileNotFoundError(f"The path does not exist: {target}")
    return target


def backup_if_exists(target: Path) -> Path | None:
    if not target.exists() or target.is_dir():
        return None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"{target.name}.jarvis-backup-{stamp}")
    shutil.copy2(target, backup)
    return backup


def confirm_action(description: str) -> bool:
    speak(f"Confirmation required. {description}. Press Control Shift Space and say confirm, or say cancel.")
    keyboard.wait(CONFIRM_HOTKEY)
    answer = transcribe(record_command()).lower().strip()
    exact_yes = {"yes", "confirm", "confirmed", "proceed", "do it", "okay confirm"}
    return answer.rstrip(".!?") in exact_yes


def deterministic_plan(command: str) -> dict[str, Any] | None:
    raw = command.strip().rstrip(".!?")
    text = raw.lower()
    app_aliases = sorted(APPLICATIONS, key=len, reverse=True)

    if text in {"exit", "quit", "goodbye", "stop jarvis"}:
        return {"confidence": 1.0, "response": "Goodbye.", "steps": [{"action": "exit", "arguments": {}}]}

    open_type_press = re.match(
        r"^(?:open|launch|start)\s+(.+?)[, ]+"
        r"(?:and\s+)?(?:type|write)\s+(.+?)[, ]+"
        r"(?:and\s+)?press\s+(.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if open_type_press:
        app_name = open_type_press.group(1).strip(" ,")
        typed_text = open_type_press.group(2).strip(" ,")
        key_text = open_type_press.group(3).lower().strip(" ,")
        for old, new in {
            "control": "ctrl",
            "escape": "esc",
            "windows": "win",
            "return": "enter",
            "+": " ",
            " and ": " ",
        }.items():
            key_text = key_text.replace(old, new)
        keys = [key for key in key_text.split() if key]
        return {
            "confidence": 1.0,
            "response": f"Opening {app_name}, typing the text, and pressing the shortcut.",
            "steps": [
                {"action": "open_app", "arguments": {"app": app_name}},
                {"action": "type_text", "arguments": {"text": typed_text}},
                {"action": "hotkey", "arguments": {"keys": keys}},
            ],
        }

    create_and_open = re.match(
        r"^create (?:a )?folder (?:called|named) (.+?) "
        r"(?:on|in) (?:my )?(desktop|documents|downloads)"
        r"(?: and open it)?$",
        raw,
        flags=re.IGNORECASE,
    )
    if create_and_open:
        folder_name = create_and_open.group(1).strip(" ,")
        root = create_and_open.group(2).title()
        path = f"{root}/{folder_name}"
        steps = [
            {"action": "create_folder", "arguments": {"path": path}}
        ]
        if text.endswith("and open it"):
            steps.append(
                {"action": "open_path", "arguments": {"path": path}}
            )
        return {
            "confidence": 1.0,
            "response": f"Creating {folder_name}.",
            "steps": steps,
        }

    delete_from_root = re.match(
        r"^delete (.+?) (?:on|from) (?:my )?"
        r"(desktop|documents|downloads)$",
        raw,
        flags=re.IGNORECASE,
    )
    if delete_from_root:
        item = delete_from_root.group(1).strip(" ,")
        root = delete_from_root.group(2).title()
        return {
            "confidence": 1.0,
            "response": f"Sending {item} to the Recycle Bin.",
            "steps": [
                {
                    "action": "delete_to_recycle_bin",
                    "arguments": {"path": f"{root}/{item}"},
                }
            ],
        }

    open_and_type = re.match(
        r"^(?:open|launch|start)\s+(.+?)\s+(?:and then|and|then)\s+(?:type|write)\s+(.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if open_and_type:
        app_name = open_and_type.group(1).strip()
        typed_text = open_and_type.group(2).strip()
        has_later_action = re.search(
            r"[,;]\s*(?:and\s+)?"
            r"(?:save|move|copy|rename|delete|close|press|search)\b",
            typed_text,
            flags=re.IGNORECASE,
        )
        if app_name and typed_text and not has_later_action:
            return {
                "confidence": 1.0,
                "response": f"Opening {app_name} and typing the text.",
                "steps": [
                    {"action": "open_app", "arguments": {"app": app_name}},
                    {"action": "type_text", "arguments": {"text": typed_text}},
                ],
            }

    for prefix in ("open ", "launch ", "start "):
        if text.startswith(prefix):
            requested = raw[len(prefix):].strip()
            requested_lower = requested.lower()

            if requested_lower in {"it", "that", "this"}:
                break

            if requested_lower.startswith(("folder ", "file ")):
                break

            has_more_actions = (
                "," in requested
                or ";" in requested
                or re.search(
                    r"\b(?:and then|then|and)\s+"
                    r"(?:type|write|save|move|copy|rename|delete|close|search|press)\b",
                    requested,
                    flags=re.IGNORECASE,
                )
            )
            if has_more_actions:
                break

            configured_name = next(
                (
                    app
                    for app in app_aliases
                    if requested_lower == app
                ),
                requested,
            )
            return {
                "confidence": 1.0,
                "response": f"Opening {configured_name}.",
                "steps": [
                    {
                        "action": "open_app",
                        "arguments": {"app": configured_name},
                    }
                ],
            }

    for prefix in (
        "search youtube for ",
        "search on youtube for ",
        "find on youtube ",
        "youtube ",
    ):
        if text.startswith(prefix):
            query = raw[len(prefix):].strip()
            if query and query.lower() not in {"it", "that", "this"}:
                return {
                    "confidence": 1.0,
                    "response": f"Searching YouTube for {query}.",
                    "steps": [
                        {
                            "action": "youtube_search",
                            "arguments": {"query": query},
                        }
                    ],
                }
            raise UnclearCommandError(
                "Tell me what you want to search for on YouTube."
            )

    for prefix in ("search google for ", "search for ", "look up ", "google "):
        if text.startswith(prefix):
            query = raw[len(prefix):].strip()
            if query and query.lower() not in {"it", "that", "this"}:
                return {"confidence": 1.0, "response": f"Searching for {query}.", "steps": [{"action": "web_search", "arguments": {"query": query}}]}
            raise UnclearCommandError(
                "Tell me what you want to search for."
            )

    for prefix in ("type ", "write "):
        if text.startswith(prefix):
            content = raw[len(prefix):]
            if content.strip():
                return {"confidence": 1.0, "response": "Typing.", "steps": [{"action": "type_text", "arguments": {"text": content}}]}
            raise UnclearCommandError

    if text.startswith("press "):
        key_text = text[6:]
        for old, new in {"control": "ctrl", "escape": "esc", "windows": "win", "return": "enter", "+": " ", " and ": " "}.items():
            key_text = key_text.replace(old, new)
        keys = [k for k in key_text.split() if k]
        if 1 <= len(keys) <= 4:
            return {"confidence": 1.0, "response": "Pressing the shortcut.", "steps": [{"action": "hotkey", "arguments": {"keys": keys}}]}
        raise UnclearCommandError

    simple_patterns = [
        (r"^(?:list|show) files in (.+)$", "list_files", lambda m: {"path": m.group(1)}),
        (r"^open folder (.+)$", "open_path", lambda m: {"path": m.group(1)}),
        (r"^read file (.+)$", "read_file", lambda m: {"path": m.group(1)}),
        (r"^file info (?:for )?(.+)$", "file_info", lambda m: {"path": m.group(1)}),
        (r"^create folder (.+)$", "create_folder", lambda m: {"path": m.group(1)}),
        (r"^take (?:a )?screenshot(?: to (.+))?$", "screenshot", lambda m: {"path": m.group(1) or "Pictures/Jarvis Screenshots"}),
        (r"^scroll (up|down)(?: (\d+))?$", "scroll", lambda m: {"amount": (1 if m.group(1) == "up" else -1) * int(m.group(2) or 5)}),
    ]
    for pattern, action, builder in simple_patterns:
        match = re.match(pattern, raw, flags=re.IGNORECASE)
        if match:
            return {"confidence": 1.0, "response": "Understood.", "steps": [{"action": action, "arguments": builder(match)}]}
    return None


def looks_conversational(command: str) -> bool:
    text = command.lower().strip()
    if not text:
        return False

    desktop_words = {
        "app", "application", "browser", "chrome", "edge", "notepad", "calculator",
        "paint", "explorer", "folder", "file", "path", "desktop", "documents",
        "downloads", "pictures", "music", "videos", "screenshot", "clipboard",
        "mouse", "click", "scroll", "key", "shortcut", "window", "tab",
    }
    if any(re.search(rf"\b{re.escape(word)}\b", text) for word in desktop_words):
        return False

    conversational_prefixes = (
        "hi", "hello", "hey", "good morning", "good afternoon", "good evening",
        "how are you", "who are you", "what are you", "what is", "what's",
        "who is", "who's", "where is", "where's", "when is", "when's",
        "why is", "why are", "how do", "how does", "how can", "can you explain",
        "explain", "define", "tell me about", "tell me a joke", "summarize",
    )
    if text.startswith(conversational_prefixes):
        return True

    return text.endswith("?")


def post_to_ollama(
    payload: dict[str, Any],
    *,
    timeout_seconds: int,
) -> dict[str, Any]:
    check_cancelled()

    model_name = str(payload.get("model", "")).lower()
    if model_name.startswith("qwen3"):
        payload["think"] = False

    try:
        response = run_cancellable(
            requests.post,
            OLLAMA_URL,
            json=payload,
            timeout=timeout_seconds,
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise RuntimeError("Ollama returned an unexpected response type.")
        return data
    except CommandCancelled:
        raise
    except requests.Timeout as exc:
        raise RuntimeError(
            f"Ollama model timed out after {timeout_seconds} seconds."
        ) from exc
    except requests.ConnectionError as exc:
        raise RuntimeError(
            f"Jarvis could not connect to Ollama at {OLLAMA_URL}: {exc}"
        ) from exc
    except requests.RequestException as exc:
        raise RuntimeError(
            f"Ollama HTTP request failed: {type(exc).__name__}: {exc}"
        ) from exc
    except ValueError as exc:
        raise RuntimeError(
            f"Ollama returned invalid JSON: {type(exc).__name__}: {exc}"
        ) from exc


def call_ollama(
    command: str,
    model: str,
    profile: CommandProfile | None = None,
) -> dict[str, Any]:
    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "keep_alive": "10m",
        "messages": [
            {"role": "system", "content": PLANNER_PROMPT},
            {
                "role": "user",
                "content": (
                    "Original user command (source of truth):\n"
                    + command
                    + (
                        "\n\nDeterministic command profile:\n"
                        + profile.to_planner_context()
                        + (
                            "\n\nUse the original command as the source of truth. "
                            "Preserve exact application names, filenames, paths, "
                            "typed text, search terms, and negative constraints. "
                            "The profile intent is descriptive only and is never an "
                            "executable action. Use only actions from the system allowlist."
                        )
                        if profile is not None
                        else ""
                    )
                ),
            },
        ],
        "options": {"temperature": 0, "num_ctx": 2048, "num_predict": 320},
    }
    timeout_seconds = (
        REASONING_TIMEOUT_SECONDS
        if model == REASONING_MODEL
        else PLANNER_TIMEOUT_SECONDS
    )
    data = post_to_ollama(
        payload,
        timeout_seconds=timeout_seconds,
    )
    content = str(data.get("message", {}).get("content", "")).strip()
    if not content:
        raise RuntimeError("The Ollama planner returned an empty response.")

    try:
        plan = json.loads(content)
    except json.JSONDecodeError as exc:
        print("Invalid planner output:", content)
        raise RuntimeError(
            f"The Ollama planner returned invalid JSON: {exc}"
        ) from exc

    if not isinstance(plan, dict):
        raise RuntimeError("The Ollama planner did not return a JSON object.")
    return plan


def call_ollama_chat(
    command: str,
    model: str = CHAT_MODEL,
    *,
    system_prompt: str = CHAT_PROMPT,
    timeout_seconds: int | None = None,
) -> str:
    payload = {
        "model": model,
        "stream": False,
        "keep_alive": "10m",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": command},
        ],
        "options": {"temperature": 0.3, "num_ctx": 2048, "num_predict": 180},
    }
    data = post_to_ollama(
        payload,
        timeout_seconds=(
            timeout_seconds
            if timeout_seconds is not None
            else CHAT_TIMEOUT_SECONDS
        ),
    )
    answer = str(data.get("message", {}).get("content", "")).strip()
    if not answer:
        raise RuntimeError("The local conversational model returned an empty response.")
    return answer


def needs_large_model(command: str) -> bool:
    text = command.lower()
    heavy_phrases = (
        "organize every",
        "organize all",
        "compare reports",
        "compare these reports",
        "summarize documents",
        "summarize these files",
        "plan my folders",
        "reorganize my folders",
        "write code",
        "debug this code",
        "analyze this document",
        "analyze these documents",
    )
    return any(phrase in text for phrase in heavy_phrases)


def hybrid_plan(
    command: str,
    profile: CommandProfile,
    decision: RouteDecision,
) -> dict[str, Any]:
    if decision.route == Route.SESSION_CONTEXT:
        context = session_context_plan(command)
        if context is None:
            raise UnclearCommandError(
                "I could not resolve that reference from the current session."
            )
        return context

    if decision.route == Route.INSTANT:
        fast = deterministic_plan(command)
        if fast is not None:
            return fast

        print(
            "[Command Distiller] Instant handler mismatch; "
            "falling back to the small planner."
        )
        decision = RouteDecision(
            Route.PLANNER_SMALL,
            "The deterministic parser did not produce a plan.",
            model_role="planner",
        )

    if decision.route == Route.CHAT_SMALL:
        answer = call_ollama_chat(command, CHAT_MODEL)
        return {
            "confidence": 1.0,
            "response": answer,
            "steps": [
                {
                    "action": "respond",
                    "arguments": {"text": answer},
                }
            ],
        }

    if decision.route == Route.REASONING_LARGE:
        answer = call_ollama_chat(
            command,
            REASONING_MODEL,
            system_prompt=REASONING_PROMPT,
            timeout_seconds=REASONING_TIMEOUT_SECONDS,
        )
        return {
            "confidence": 1.0,
            "response": answer,
            "steps": [
                {
                    "action": "respond",
                    "arguments": {"text": answer},
                }
            ],
        }

    if decision.route == Route.BLOCKED:
        raise UnsafePlanError(
            "Permanent deletion and protected Windows locations are blocked."
        )

    if decision.route == Route.CLARIFY:
        if profile.intent == "save_location_missing":
            destination = profile.entities.get("destination", "the file")
            set_pending_clarification(
                kind="save_file",
                original_command=command,
                missing_field="save_folder",
                data={
                    "app": profile.entities.get("app", "Notepad"),
                    "text": profile.entities.get("text", ""),
                    "destination": destination,
                    "folder": "",
                },
                constraints=profile.constraints,
            )
            raise UnclearCommandError(
                f"Where should I save {destination}? "
                "For example, say Desktop or Documents. "
                "You can also say cancel."
            )

        if profile.intent == "file_move_ambiguous":
            source = profile.entities.get("source", "the file")
            destination = profile.entities.get("destination", "")
            set_pending_clarification(
                kind="move_file",
                original_command=command,
                missing_field="source_folder",
                data={
                    "source": source,
                    "source_folder": "",
                    "destination": destination,
                },
                constraints=profile.constraints,
            )
            raise UnclearCommandError(
                f"Which folder contains {source}? "
                "For example, say Downloads or Desktop. "
                "You can also say cancel."
            )

        raise UnclearCommandError(
            "Please rephrase that request more specifically."
        )

    plan = call_ollama(command, FAST_MODEL, profile)
    try:
        confidence = float(plan.get("confidence", 0))
    except (TypeError, ValueError):
        confidence = 0.0

    steps = plan.get("steps")
    if (
        confidence >= 0.75
        and isinstance(steps, list)
        and 1 <= len(steps) <= MAX_PLAN_STEPS
    ):
        return plan

    return {
        "confidence": 0.75,
        "response": "Please rephrase the desktop command more specifically.",
        "steps": [
            {
                "action": "respond",
                "arguments": {
                    "text": "Please rephrase the desktop command more specifically."
                },
            }
        ],
    }



def sanitize_plan(
    plan: dict[str, Any],
    profile: CommandProfile,
) -> dict[str, Any]:
    if not isinstance(plan, dict):
        return plan

    raw_steps = plan.get("steps")
    if not isinstance(raw_steps, list):
        return plan

    clean_steps: list[dict[str, Any]] = []
    forbidden_by_constraint: set[str] = set()

    if "do_not_move" in profile.constraints:
        forbidden_by_constraint.add("move_file")
    if "do_not_delete" in profile.constraints:
        forbidden_by_constraint.add("delete_to_recycle_bin")
    if "do_not_execute" in profile.constraints or "preview_only" in profile.constraints:
        forbidden_by_constraint.update(ALLOWED_ACTIONS - {"respond"})

    for step in raw_steps:
        if not isinstance(step, dict):
            clean_steps.append(step)
            continue

        action = str(step.get("action", "")).strip()
        arguments = step.get("arguments", {})
        if not isinstance(arguments, dict):
            arguments = {}

        if action == "plan_desktop_actions":
            raise UnclearCommandError(
                "The planner returned a descriptive label instead of executable steps."
            )

        if action in forbidden_by_constraint:
            raise UnsafePlanError(
                f"The plan violates the constraint that forbids {action.replace('_', ' ')}."
            )

        if (
            "do_not_overwrite" in profile.constraints
            and action in {"create_file", "copy_file", "move_file"}
        ):
            arguments = {
                **arguments,
                "overwrite": False,
            }

        if action == "press_key":
            key_text = str(arguments.get("key", "")).lower().strip()
            normalized = key_text.replace("+", " ")
            normalized = normalized.replace("control", "ctrl")
            normalized = normalized.replace("windows", "win")
            keys = [key for key in normalized.split() if key]
            modifiers = {"ctrl", "shift", "alt", "win"}
            if len(keys) >= 2 and any(key in modifiers for key in keys):
                action = "hotkey"
                arguments = {"keys": keys}

        for value in arguments.values():
            if not isinstance(value, str):
                continue
            lower_value = value.lower()
            if (
                "\\users\\username\\" in lower_value
                or "\\users\\your_name\\" in lower_value
                or "<username>" in lower_value
            ):
                raise UnclearCommandError(
                    "The planner guessed a Windows username or file path. "
                    "Please provide the exact source path."
                )

        clean_steps.append(
            {
                "action": action,
                "arguments": arguments,
            }
        )

    return {
        **plan,
        "steps": clean_steps,
    }


def validate_plan(plan: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(plan, dict):
        raise UnsafePlanError("The planner did not return an object.")
    steps = plan.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_PLAN_STEPS:
        raise UnsafePlanError("The plan has an invalid number of steps.")
    confidence = float(plan.get("confidence", 0))
    if confidence < 0.75:
        raise UnclearCommandError
    clean_steps = []
    for step in steps:
        if not isinstance(step, dict):
            raise UnsafePlanError("A plan step is invalid.")
        action = str(step.get("action", ""))
        arguments = step.get("arguments", {})
        if action not in ALLOWED_ACTIONS or not isinstance(arguments, dict):
            raise UnsafePlanError(f"Blocked action: {action}")
        clean_steps.append({"action": action, "arguments": arguments})
    return {"confidence": confidence, "response": str(plan.get("response", "")), "steps": clean_steps}


def plan_description(plan: dict[str, Any]) -> str:
    descriptions = []
    for step in plan["steps"]:
        a, x = step["action"], step["arguments"]
        if a in {"move_file", "copy_file"}:
            descriptions.append(f"{a.replace('_', ' ')} from {x.get('source')} to {x.get('destination')}")
        elif a == "rename_file":
            descriptions.append(f"rename {x.get('path')} to {x.get('new_name')}")
        elif a == "delete_to_recycle_bin":
            descriptions.append(f"send {x.get('path')} to the Recycle Bin")
        elif a in {"click", "double_click"}:
            descriptions.append(f"{a.replace('_', ' ')} at {x.get('x')}, {x.get('y')}")
        else:
            descriptions.append(a.replace("_", " "))
    return ", then ".join(descriptions)



def normalize_app_name(name: str) -> str:
    name = name.lower().strip()
    name = re.sub(r"\.(exe|lnk|url|appref-ms)$", "", name)
    name = re.sub(r"\b(2024|2025|2026)\b", "", name)
    name = re.sub(r"[^a-z0-9]+", " ", name)
    return re.sub(r"\s+", " ", name).strip()


def app_search_locations() -> list[Path]:
    locations = [
        HOME / "Desktop",
        Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop",
        Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
        Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
    ]
    return [path.resolve(strict=False) for path in locations if str(path).strip()]


def shortcut_candidates() -> list[tuple[str, Path]]:
    candidates: list[tuple[str, Path]] = []
    extensions = {".lnk", ".url", ".appref-ms", ".exe"}
    for root in app_search_locations():
        if not root.exists():
            continue
        try:
            for path in root.rglob("*"):
                if path.is_file() and path.suffix.lower() in extensions:
                    candidates.append((normalize_app_name(path.stem), path))
        except (PermissionError, OSError):
            continue
    return candidates


def find_best_shortcut(requested_app: str) -> Path | None:
    requested = normalize_app_name(requested_app)
    best_path = None
    best_score = 0.0
    for candidate_name, path in shortcut_candidates():
        if requested == candidate_name:
            return path
        if requested in candidate_name or candidate_name in requested:
            score = 0.93
        else:
            score = difflib.SequenceMatcher(None, requested, candidate_name).ratio()
        if score > best_score:
            best_score = score
            best_path = path
    return best_path if best_score >= 0.72 else None


def get_start_apps() -> list[tuple[str, str]]:
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-Command", "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"],
            capture_output=True, text=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode != 0 or not result.stdout.strip():
            return []
        data = json.loads(result.stdout)
        if isinstance(data, dict):
            data = [data]
        return [(str(x.get("Name","")).strip(), str(x.get("AppID","")).strip())
                for x in data if x.get("Name") and x.get("AppID")]
    except Exception:
        return []


def find_best_start_app(requested_app: str) -> tuple[str, str] | None:
    requested = normalize_app_name(requested_app)
    best = None
    best_score = 0.0
    for name, app_id in get_start_apps():
        candidate = normalize_app_name(name)
        if requested == candidate:
            return name, app_id
        if requested in candidate or candidate in requested:
            score = 0.93
        else:
            score = difflib.SequenceMatcher(None, requested, candidate).ratio()
        if score > best_score:
            best_score = score
            best = (name, app_id)
    return best if best_score >= 0.72 else None


def capture_screenshot_windows(target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    escaped = str(target).replace("'", "''")
    script = f"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$bounds = [System.Windows.Forms.SystemInformation]::VirtualScreen
$bitmap = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)
$graphics.CopyFromScreen($bounds.Left, $bounds.Top, 0, 0, $bitmap.Size)
$bitmap.Save('{escaped}', [System.Drawing.Imaging.ImageFormat]::Png)
$graphics.Dispose()
$bitmap.Dispose()
"""
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True, text=True, timeout=15,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode != 0 or not target.exists():
        raise RuntimeError(result.stderr.strip() or "Windows screenshot capture failed.")


def open_app(app: str) -> str:
    requested = app.strip()
    key = requested.lower()

    if key in APPLICATIONS:
        executable = os.path.expandvars(APPLICATIONS[key])
        try:
            if "\\" not in executable or Path(executable).exists():
                subprocess.Popen([executable])
                return f"Opened {requested}."
        except OSError:
            pass

    path_command = shutil.which(requested) or shutil.which(requested + ".exe")
    if path_command:
        subprocess.Popen([path_command])
        return f"Opened {requested}."

    shortcut = find_best_shortcut(requested)
    if shortcut is not None:
        os.startfile(str(shortcut))
        return f"Opened {shortcut.stem}."

    start_app = find_best_start_app(requested)
    if start_app is not None:
        display_name, app_id = start_app
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + app_id])
        return f"Opened {display_name}."

    pyautogui.press("win")
    time.sleep(0.35)
    pyautogui.write(requested, interval=0.03)
    time.sleep(1.0)
    pyautogui.press("enter")
    return f"Asked Windows to open {requested}."


def open_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Only valid HTTP or HTTPS addresses are allowed.")
    webbrowser.open(url)
    return "Opened the website."


def run_step(action: str, args: dict[str, Any]) -> str:
    check_cancelled()
    if action == "respond":
        response_text = str(args.get("text", "")).strip()
        if response_text:
            remember_answer(response_text)
        return response_text
    if action == "exit":
        raise SystemExit
    if action == "open_app":
        app = str(args.get("app", "")).strip()
        result = open_app(app)
        remember_app(app)
        return result
    if action == "open_url":
        return open_url(str(args.get("url", "")))
    if action == "web_search":
        query = str(args.get("query", "")).strip()
        if not query:
            raise ValueError("The search query is empty.")
        webbrowser.open("https://www.google.com/search?q=" + quote_plus(query))
        remember_search(query, "google")
        return f"Searched for {query}."
    if action == "youtube_search":
        query = str(args.get("query", "")).strip()
        if not query:
            raise ValueError("The YouTube search query is empty.")
        webbrowser.open(
            "https://www.youtube.com/results?search_query=" + quote_plus(query)
        )
        remember_search(query, "youtube")
        return f"Searched YouTube for {query}."
    if action == "continue_answer":
        previous = str(args.get("previous", "")).strip()
        if not previous:
            raise ValueError("There is no previous answer to continue.")
        continuation = call_ollama_chat(
            "Continue the following answer without repeating it. "
            "Remain concise and continue naturally:\n\n" + previous,
            CHAT_MODEL,
        )
        remember_answer(continuation)
        return continuation
    if action == "type_text":
        text = str(args.get("text", ""))
        if not text or len(text) > MAX_TYPE_CHARS:
            raise ValueError("The text is empty or too long.")
        time.sleep(0.8)
        pyautogui.write(text, interval=0.012)
        remember_typed_text(text)
        return "Typed the text."
    if action == "hotkey":
        keys = [str(k).lower() for k in args.get("keys", [])]
        allowed = {"ctrl", "shift", "alt", "win", "a", "c", "v", "x", "z", "y", "s", "o", "n", "f", "p", "enter", "tab", "esc", "left", "right", "up", "down", "delete", "backspace", "home", "end", "pageup", "pagedown", "f4", "f5", "f11"}
        if not keys or len(keys) > 4 or any(k not in allowed for k in keys):
            raise PermissionError("That shortcut is not allowed.")
        pyautogui.hotkey(*keys)
        return "Pressed the shortcut."
    if action == "press_key":
        key = str(args.get("key", "")).lower().strip()
        normalized = key.replace("+", " ").replace("control", "ctrl")
        keys = [part for part in normalized.split() if part]
        if len(keys) >= 2 and any(
            part in {"ctrl", "shift", "alt", "win"}
            for part in keys
        ):
            pyautogui.hotkey(*keys)
            return "Pressed the shortcut."
        presses = max(1, min(int(args.get("presses", 1)), 20))
        pyautogui.press(key, presses=presses, interval=0.08)
        return f"Pressed {key}."
    if action == "copy_text":
        copied = str(args.get("text", ""))
        pyperclip.copy(copied)
        SESSION.clipboard_text = trim_memory_text(copied)
        set_reference("clipboard", copied)
        return "Copied the text."
    if action == "paste_clipboard":
        refresh_clipboard_memory()
        pyautogui.hotkey("ctrl", "v")
        if SESSION.clipboard_text:
            remember_typed_text(SESSION.clipboard_text)
        return "Pasted the clipboard."
    if action == "scroll":
        amount = max(-50, min(50, int(args.get("amount", 0))))
        pyautogui.scroll(amount)
        return "Scrolled."
    if action == "move_mouse":
        x, y = int(args.get("x")), int(args.get("y"))
        duration = max(0.0, min(float(args.get("duration", 0.3)), 3.0))
        pyautogui.moveTo(x, y, duration=duration)
        return "Moved the mouse."
    if action in {"click", "double_click"}:
        x, y = args.get("x"), args.get("y")
        button = str(args.get("button", "left"))
        if button not in {"left", "right", "middle"}:
            raise ValueError("Invalid mouse button.")
        kwargs = {"button": button}
        if x is not None and y is not None:
            kwargs.update({"x": int(x), "y": int(y)})
        (pyautogui.doubleClick if action == "double_click" else pyautogui.click)(**kwargs)
        return "Clicked."
    if action == "screenshot":
        requested = str(args.get("path", "Pictures/Jarvis Screenshots"))
        target = resolve_safe_path(requested)
        if target.suffix.lower() != ".png":
            target.mkdir(parents=True, exist_ok=True)
            target = target / f"screenshot-{datetime.now():%Y%m%d-%H%M%S}.png"
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
        capture_screenshot_windows(target)
        remember_path(target, screenshot=True)
        return f"Saved screenshot as {target.name}."
    if action == "create_folder":
        target = resolve_safe_path(str(args.get("path", "")))
        target.mkdir(parents=True, exist_ok=True)
        remember_path(target)
        return f"Created folder {target.name}."
    if action == "create_file":
        target = resolve_safe_path(str(args.get("path", "")))
        if target.suffix == "":
            raise ValueError("A file extension is required.")
        target.parent.mkdir(parents=True, exist_ok=True)
        overwrite = bool(args.get("overwrite", True))
        if target.exists() and not overwrite:
            raise FileExistsError(
                f"{target.name} already exists and overwrite is disabled."
            )
        backup = backup_if_exists(target) if overwrite else None
        target.write_text(str(args.get("content", "")), encoding="utf-8")
        remember_path(target)
        return f"Created {target.name}." + (f" Backed up the previous file as {backup.name}." if backup else "")
    if action == "read_file":
        target = resolve_safe_path(str(args.get("path", "")), must_exist=True)
        if not target.is_file():
            raise ValueError("That path is not a file.")
        if target.stat().st_size > 2_000_000:
            raise ValueError("That file is too large for voice reading.")
        try:
            content = target.read_text(encoding="utf-8")[:MAX_FILE_READ_CHARS]
        except UnicodeDecodeError as exc:
            raise ValueError("That is not a supported text file.") from exc
        print(f"\n--- {target} ---\n{content}\n--- end ---")
        remember_path(target)
        spoken = re.sub(r"\s+", " ", content)[:900]
        return spoken or "The file is empty."
    if action == "list_files":
        target = resolve_safe_path(str(args.get("path", "")), must_exist=True)
        if not target.is_dir():
            raise ValueError("That path is not a folder.")
        items = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))[:30]
        remember_path(target)
        if not items:
            return "The folder is empty."
        print("\n".join(f"[{'DIR' if p.is_dir() else 'FILE'}] {p.name}" for p in items))
        return "The first items are: " + ", ".join(p.name for p in items[:12])
    if action == "find_files":
        root = resolve_safe_path(str(args.get("path", "")), must_exist=True)
        pattern = str(args.get("pattern", "")).strip()
        if not pattern or not root.is_dir():
            raise ValueError("A folder and search pattern are required.")
        found = [p for p in root.rglob("*") if pattern.lower() in p.name.lower()][:50]
        remember_path(root)
        if found:
            remember_path(found[0])
        print("\n".join(str(p) for p in found))
        return f"Found {len(found)} matching items." if found else "No matching files were found."
    if action in {"copy_file", "move_file"}:
        source = resolve_safe_path(str(args.get("source", "")), must_exist=True)
        destination = resolve_safe_path(str(args.get("destination", "")))
        destination.parent.mkdir(parents=True, exist_ok=True)
        overwrite = bool(args.get("overwrite", True))

        if destination.exists() and not overwrite:
            raise FileExistsError(
                f"{destination.name} already exists and overwrite is disabled."
            )

        backup = backup_if_exists(destination) if overwrite else None
        if source.is_dir():
            if action == "copy_file":
                shutil.copytree(
                    source,
                    destination,
                    dirs_exist_ok=overwrite,
                )
            else:
                shutil.move(str(source), str(destination))
        else:
            (
                shutil.copy2
                if action == "copy_file"
                else shutil.move
            )(str(source), str(destination))

        remember_path(destination)
        return f"{action.replace('_', ' ').capitalize()} completed." + (f" Existing destination backed up as {backup.name}." if backup else "")
    if action == "rename_file":
        source = resolve_safe_path(str(args.get("path", "")), must_exist=True)
        new_name = str(args.get("new_name", "")).strip()
        if not new_name or Path(new_name).name != new_name or new_name in {".", ".."}:
            raise ValueError("The new name is invalid.")
        destination = resolve_safe_path(str(source.parent / new_name))
        if destination.exists():
            raise FileExistsError("An item with that name already exists.")
        source.rename(destination)
        forget_path(source)
        remember_path(destination)
        return f"Renamed it to {new_name}."
    if action == "delete_to_recycle_bin":
        target = resolve_safe_path(str(args.get("path", "")), must_exist=True)
        if target in APPROVED_ROOTS:
            raise PermissionError("Jarvis will not delete an approved root folder.")
        send2trash(str(target))
        forget_path(target)
        return f"Sent {target.name} to the Recycle Bin."
    if action == "open_path":
        target = resolve_safe_path(str(args.get("path", "")), must_exist=True)
        os.startfile(str(target))
        remember_path(target)
        return f"Opened {target.name}."
    if action == "file_info":
        target = resolve_safe_path(str(args.get("path", "")), must_exist=True)
        stat = target.stat()
        kind = "folder" if target.is_dir() else "file"
        size = stat.st_size
        modified = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")
        print(json.dumps({"path": str(target), "type": kind, "size_bytes": size, "modified": modified}, indent=2))
        remember_path(target)
        return f"It is a {kind}, {size} bytes, last modified {modified}."
    raise UnsafePlanError(f"Action not implemented: {action}")


def execute_plan(plan: dict[str, Any]) -> str:
    check_cancelled()
    risky = any(step["action"] in RISKY_ACTIONS for step in plan["steps"])
    if risky and not confirm_action(plan_description(plan)):
        return "Cancelled."
    results = []
    for step in plan["steps"]:
        check_cancelled()
        results.append(run_step(step["action"], step["arguments"]))
    return plan.get("response") or results[-1] or "Done."


def startup_checks() -> list[str]:
    issues = []
    if not os.environ.get("GROQ_API_KEY", "").strip():
        issues.append("GROQ_API_KEY is missing")
    try:
        response = requests.get(OLLAMA_TAGS_URL, timeout=5)
        response.raise_for_status()
        installed = {item.get("name", "") for item in response.json().get("models", [])}
        for model in {CHAT_MODEL, FAST_MODEL, REASONING_MODEL}:
            if not any(
                name == model or name.startswith(model + ":")
                for name in installed
            ):
                issues.append(f"Ollama model {model} is not installed")
    except requests.RequestException as exc:
        issues.append(
            f"Ollama startup check failed at {OLLAMA_TAGS_URL}: "
            f"{type(exc).__name__}: {exc}"
        )

    if WAKEWORD_ENABLED and importlib.util.find_spec("openwakeword") is None:
        issues.append(
            "openWakeWord is not installed; Hey Jarvis is disabled. "
            "Run: python -m pip install openwakeword"
        )

    return issues


def process_command(command: str) -> None:
    check_cancelled()
    if not command:
        speak("No command was entered.")
        return

    refresh_clipboard_memory()

    pending_plan = resolve_pending_clarification(command)
    if pending_plan is not None:
        print("[Pending clarification] resolved without model routing")
        plan = validate_plan(pending_plan)
    else:
        profile = distill_command(command)
        decision = classify_command(profile)
        print(format_routing_report(profile, decision))

        check_cancelled()
        raw_plan = hybrid_plan(
            command,
            profile,
            decision,
        )
        plan = validate_plan(
            sanitize_plan(
                raw_plan,
                profile,
            )
        )
    check_cancelled()
    print("Plan:", json.dumps(plan, indent=2, ensure_ascii=False))
    result = execute_plan(plan)
    check_cancelled()
    speak(result)


def main() -> None:
    print("=" * 72)
    print(f"Running file : {Path(__file__).resolve()}")
    print(f"Build ID     : {BUILD_ID}")
    print(f"Ollama URL   : {OLLAMA_URL}")
    print(f"Chat model   : {CHAT_MODEL}")
    print(f"Planner model: {FAST_MODEL}")
    print(f"Heavy model  : {REASONING_MODEL}")
    print("Command distiller: Fix 11 routing repair")
    print("Complexity classifier: enabled")
    print("Session memory: enabled")
    print("Pending clarification memory: enabled")
    print(
        "Wake word    : "
        + ("Hey Jarvis (local)" if WAKEWORD_ENABLED else "disabled")
    )
    print("=" * 72)

    issues = startup_checks()
    if issues:
        print("Startup checks:")
        for issue in issues:
            print(" -", issue)
        speak("Jarvis started with configuration warnings. Check the console.")
    else:
        speak(
            "Jarvis Phase 3 pending clarification build is ready. "
            "Say Hey Jarvis after the local listener loads, "
            "or use the voice and typing hotkeys."
        )

    print("\nControls:")
    print("  Hey Jarvis        Local hands-free activation")
    print("  Ctrl+Shift+Space  Backup voice command")
    print("  Ctrl+Shift+T      Typed command")
    print("  Esc               Cancel the active request immediately")
    print("  Ctrl+C            Close Jarvis\n")

    keyboard.add_hotkey(VOICE_HOTKEY, request_voice_mode, suppress=False)
    keyboard.add_hotkey(TYPING_HOTKEY, request_typing_mode, suppress=False)
    keyboard.add_hotkey(CANCEL_HOTKEY, cancel_active_command, suppress=False)

    global WAKEWORD_LISTENER
    if WAKEWORD_ENABLED:
        WAKEWORD_LISTENER = WakeWordListener(
            request_wakeword_mode,
            threshold=WAKEWORD_THRESHOLD,
            vad_threshold=WAKEWORD_VAD_THRESHOLD,
            input_device=WAKEWORD_INPUT_DEVICE,
        )
        WAKEWORD_LISTENER.start()
    else:
        print("[Wake word] Disabled by JARVIS_WAKEWORD_ENABLED.")

    try:
        while True:
            mode = ACTIVATION_QUEUE.get()
            if BUSY_EVENT.is_set():
                continue

            pause_wakeword_listener()
            BUSY_EVENT.set()
            CANCEL_EVENT.clear()
            try:
                if mode == "typing":
                    command = get_typed_command()
                    if command is None:
                        print("Typing mode cancelled. Jarvis is ready.")
                        continue
                else:
                    if mode == "wakeword":
                        print(
                            "Hey Jarvis detected. "
                            "Speak your command after the beep."
                        )
                        play_activation_tone()
                        time.sleep(0.10)
                    command = transcribe(record_command())

                process_command(command)

            except CommandCancelled:
                print("Jarvis is ready for another command.")
            except SystemExit:
                speak("Goodbye.")
                break
            except UnclearCommandError as exc:
                message = str(exc).strip()
                speak(
                    message
                    or (
                        "I could not understand that command. "
                        "Press Control Shift T to type it instead."
                    )
                )
            except json.JSONDecodeError:
                speak("The local model returned an invalid plan. Nothing was executed.")
            except (UnsafePlanError, PermissionError) as exc:
                print("Safety block:", exc)
                speak(f"I blocked that request. {exc}")
            except RuntimeError as exc:
                print("Configuration error:", exc)
                speak(str(exc))
            except KeyboardInterrupt:
                break
            except Exception as exc:
                print(f"Error: {type(exc).__name__}: {exc}")
                speak(f"I could not complete that action. {exc}")
            finally:
                CANCEL_EVENT.clear()
                BUSY_EVENT.clear()
                resume_wakeword_listener()
                print(
                    "\nJarvis ready: say Hey Jarvis | "
                    "voice Ctrl+Shift+Space | "
                    "type Ctrl+Shift+T | cancel Esc"
                )
    finally:
        if WAKEWORD_LISTENER is not None:
            WAKEWORD_LISTENER.stop()
        keyboard.unhook_all_hotkeys()


if __name__ == "__main__":
    main()
