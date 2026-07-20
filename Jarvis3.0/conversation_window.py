from __future__ import annotations

import json
from pathlib import Path
import sys
import tkinter as tk
from tkinter import ttk
from typing import Any


class ConversationWindow:
    def __init__(self, root: tk.Tk, event_file: Path) -> None:
        self.root = root
        self.event_file = event_file
        self.file_position = 0

        root.title("Jarvis Conversation")
        root.geometry("720x620")
        root.minsize(460, 360)

        self.status_text = tk.StringVar(value="Starting…")

        container = ttk.Frame(root, padding=12)
        container.pack(fill="both", expand=True)

        title = ttk.Label(
            container,
            text="JARVIS",
            font=("Segoe UI", 18, "bold"),
        )
        title.pack(anchor="w")

        status = ttk.Label(
            container,
            textvariable=self.status_text,
            font=("Segoe UI", 10),
        )
        status.pack(anchor="w", pady=(0, 10))

        transcript_frame = ttk.Frame(container)
        transcript_frame.pack(fill="both", expand=True)

        scrollbar = ttk.Scrollbar(
            transcript_frame,
            orient="vertical",
        )
        scrollbar.pack(side="right", fill="y")

        self.transcript = tk.Text(
            transcript_frame,
            wrap="word",
            state="disabled",
            font=("Segoe UI", 11),
            padx=12,
            pady=12,
            yscrollcommand=scrollbar.set,
            borderwidth=1,
            relief="solid",
        )
        self.transcript.pack(
            side="left",
            fill="both",
            expand=True,
        )
        scrollbar.config(command=self.transcript.yview)

        self.transcript.tag_configure(
            "user_label",
            font=("Segoe UI", 10, "bold"),
            spacing1=12,
        )
        self.transcript.tag_configure(
            "assistant_label",
            font=("Segoe UI", 10, "bold"),
            spacing1=12,
        )
        self.transcript.tag_configure(
            "user_text",
            lmargin1=8,
            lmargin2=8,
            spacing3=8,
        )
        self.transcript.tag_configure(
            "assistant_text",
            lmargin1=8,
            lmargin2=8,
            spacing3=8,
        )
        self.transcript.tag_configure(
            "system_text",
            font=("Segoe UI", 9, "italic"),
            spacing1=8,
            spacing3=8,
        )

        button_frame = ttk.Frame(container)
        button_frame.pack(fill="x", pady=(10, 0))

        clear_button = ttk.Button(
            button_frame,
            text="Clear conversation",
            command=self.clear_transcript,
        )
        clear_button.pack(side="right")

        self.root.after(150, self.poll_events)

    def clear_transcript(self) -> None:
        self.transcript.configure(state="normal")
        self.transcript.delete("1.0", "end")
        self.transcript.configure(state="disabled")

    def append_message(self, role: str, text: str) -> None:
        clean = str(text).strip()
        if not clean:
            return

        if role == "user":
            label = "You"
            label_tag = "user_label"
            text_tag = "user_text"
        else:
            label = "Jarvis"
            label_tag = "assistant_label"
            text_tag = "assistant_text"

        self.transcript.configure(state="normal")
        self.transcript.insert("end", f"{label}\n", label_tag)
        self.transcript.insert("end", clean + "\n", text_tag)
        self.transcript.configure(state="disabled")
        self.transcript.see("end")

    def append_system(self, text: str) -> None:
        clean = str(text).strip()
        if not clean:
            return
        self.transcript.configure(state="normal")
        self.transcript.insert(
            "end",
            clean + "\n",
            "system_text",
        )
        self.transcript.configure(state="disabled")
        self.transcript.see("end")

    def handle_event(self, event: dict[str, Any]) -> None:
        event_type = str(event.get("type", ""))

        if event_type == "message":
            self.append_message(
                str(event.get("role", "assistant")),
                str(event.get("text", "")),
            )
            return

        if event_type == "status":
            status = str(event.get("text", "")).strip()
            if status:
                self.status_text.set(status)
            return

        if event_type == "system":
            self.append_system(str(event.get("text", "")))

    def poll_events(self) -> None:
        try:
            if self.event_file.exists():
                with self.event_file.open(
                    "r",
                    encoding="utf-8",
                ) as handle:
                    handle.seek(self.file_position)

                    while True:
                        line = handle.readline()
                        if not line:
                            break

                        self.file_position = handle.tell()
                        try:
                            event = json.loads(line)
                        except json.JSONDecodeError:
                            continue

                        if isinstance(event, dict):
                            self.handle_event(event)
        except (OSError, PermissionError):
            pass
        finally:
            self.root.after(180, self.poll_events)


def main() -> None:
    event_file = (
        Path(sys.argv[1]).resolve()
        if len(sys.argv) > 1
        else Path(__file__).resolve().parent
        / "logs"
        / "conversation_live.jsonl"
    )
    event_file.parent.mkdir(parents=True, exist_ok=True)

    root = tk.Tk()
    ConversationWindow(root, event_file)
    root.mainloop()


if __name__ == "__main__":
    main()
