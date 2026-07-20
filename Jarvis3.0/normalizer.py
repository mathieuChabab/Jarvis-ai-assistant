from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import re
from typing import Any


_CONTEXT_COMMANDS = {
    "open it",
    "open that",
    "open the last thing",
    "open last thing",
    "open the screenshot",
    "open screenshot",
    "open last screenshot",
    "open the last screenshot",
    "show the screenshot",
    "show last screenshot",
    "open the last folder",
    "open last folder",
    "open that folder",
    "type that",
    "type it",
    "write that",
    "write it",
    "type the clipboard",
    "type clipboard",
    "paste the clipboard",
    "paste clipboard",
    "search the same thing",
    "search that again",
    "repeat the search",
    "search the same thing on youtube",
    "search that on youtube",
    "search it on youtube",
    "youtube the same thing",
    "continue",
    "continue that",
    "continue the answer",
    "keep going",
    "show clipboard",
    "show the clipboard",
    "what is in the clipboard",
    "what's in the clipboard",
}

_QUESTION_PREFIXES = (
    "what ",
    "what's ",
    "who ",
    "who's ",
    "why ",
    "when ",
    "where ",
    "which ",
    "how ",
    "explain ",
    "describe ",
    "define ",
    "tell me ",
    "can you explain ",
    "could you explain ",
)

_GREETING_PREFIXES = (
    "hi",
    "hello",
    "hey",
    "good morning",
    "good afternoon",
    "good evening",
    "how are you",
    "who are you",
)

_HEAVY_PHRASES = (
    "organize every",
    "organize all",
    "classify every",
    "classify all",
    "compare reports",
    "compare these reports",
    "compare documents",
    "compare several reports",
    "compare multiple reports",
    "how you would compare",
    "summarize documents",
    "summarize these files",
    "summarize all",
    "plan my folders",
    "plan how i could organize",
    "plan how to organize",
    "organize my downloads",
    "organize the downloads",
    "reorganize my folders",
    "write code",
    "write a python",
    "write python",
    "write a function",
    "write function",
    "create a python",
    "create python",
    "generate python",
    "write a program",
    "build an app",
    "debug this code",
    "analyze this document",
    "analyze these documents",
    "analyze all",
    "research and compare",
)

_SENSITIVE_TERMS = (
    "password",
    "payment",
    "purchase",
    "buy ",
    "bank transfer",
    "credit card",
    "admin command",
    "administrator command",
    "registry",
    "disable antivirus",
    "bypass security",
    "permanently delete",
)

_FILE_TERMS = (
    "file",
    "folder",
    "document",
    "documents",
    "pdf",
    "report",
    "reports",
    "downloads",
    "desktop",
)

_DESKTOP_VERBS = (
    "open",
    "launch",
    "start",
    "close",
    "minimize",
    "maximize",
    "switch",
    "type",
    "write",
    "press",
    "click",
    "scroll",
    "copy",
    "paste",
    "move",
    "rename",
    "delete",
    "create",
    "take",
    "search",
    "find",
    "save",
)


@dataclass(frozen=True)
class CommandProfile:
    raw_text: str
    normalized_text: str
    summary: str
    intent: str
    actions: tuple[str, ...] = ()
    entities: dict[str, str] = field(default_factory=dict)
    constraints: tuple[str, ...] = ()
    needs_context: bool = False
    risk_level: str = "low"
    complexity_hint: str = "medium"
    deterministic: bool = False
    ambiguous: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["actions"] = list(self.actions)
        data["constraints"] = list(self.constraints)
        return data

    def to_planner_context(self) -> str:
        payload = {
            "summary": self.summary,
            "intent": self.intent,
            "entities": self.entities,
            "constraints": list(self.constraints),
            "risk_level": self.risk_level,
            "complexity_hint": self.complexity_hint,
            "needs_context": self.needs_context,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)


def _clean_command(command: str) -> str:
    return re.sub(r"\s+", " ", str(command).strip())


def _lower_without_terminal_punctuation(text: str) -> str:
    return text.rstrip(" .!?\t\r\n").lower()


def _extract_constraints(text: str) -> tuple[str, ...]:
    lower = text.lower()
    constraints: list[str] = []

    checks = (
        ("do not overwrite", "do_not_overwrite"),
        ("don't overwrite", "do_not_overwrite"),
        ("without overwriting", "do_not_overwrite"),
        ("do not delete", "do_not_delete"),
        ("don't delete", "do_not_delete"),
        ("without deleting", "do_not_delete"),
        ("do not move", "do_not_move"),
        ("don't move", "do_not_move"),
        ("without moving", "do_not_move"),
        ("do not execute", "do_not_execute"),
        ("don't execute", "do_not_execute"),
        ("only show me", "preview_only"),
        ("but do not", "negative_constraint_present"),
    )

    for phrase, label in checks:
        if phrase in lower and label not in constraints:
            constraints.append(label)

    return tuple(constraints)


def _risk_level(text: str, actions: tuple[str, ...]) -> str:
    lower = text.lower()

    if any(term in lower for term in _SENSITIVE_TERMS):
        return "high"

    if any(
        action in {
            "delete_to_recycle_bin",
            "move_file",
            "rename_file",
            "create_file",
            "copy_file",
            "system_change",
            "click",
        }
        for action in actions
    ):
        return "medium"

    return "low"


def _profile(
    *,
    raw: str,
    normalized: str,
    summary: str,
    intent: str,
    actions: tuple[str, ...] = (),
    entities: dict[str, str] | None = None,
    constraints: tuple[str, ...] = (),
    needs_context: bool = False,
    risk_level: str | None = None,
    complexity_hint: str = "medium",
    deterministic: bool = False,
    ambiguous: bool = False,
) -> CommandProfile:
    entity_map = entities or {}
    return CommandProfile(
        raw_text=raw,
        normalized_text=normalized,
        summary=summary,
        intent=intent,
        actions=actions,
        entities=entity_map,
        constraints=constraints,
        needs_context=needs_context,
        risk_level=risk_level or _risk_level(raw, actions),
        complexity_hint=complexity_hint,
        deterministic=deterministic,
        ambiguous=ambiguous,
    )



def _is_code_generation_request(lower: str) -> bool:
    starts_like_creation = lower.startswith(
        (
            "write ",
            "create ",
            "generate ",
            "build ",
            "code ",
            "debug ",
            "implement ",
        )
    )
    code_terms = (
        "python",
        "function",
        "script",
        "program",
        "code",
        "class",
        "algorithm",
        "api",
    )
    return starts_like_creation and any(term in lower for term in code_terms)


def _is_heavy_request(lower: str) -> bool:
    if any(phrase in lower for phrase in _HEAVY_PHRASES):
        return True

    if "compare" in lower and any(
        term in lower for term in ("report", "document", "file")
    ):
        return True

    if any(term in lower for term in ("organize", "classify", "reorganize")) and any(
        term in lower for term in ("downloads", "pdf", "files", "folders")
    ):
        return True

    return False


def _has_explicit_path(value: str) -> bool:
    lower = value.lower().strip()
    return (
        "\\" in value
        or "/" in value
        or lower.startswith(
            (
                "desktop",
                "documents",
                "downloads",
                "pictures",
                "music",
                "videos",
                "c:\\",
            )
        )
    )


def distill_command(command: str) -> CommandProfile:
    """
    Create a deterministic command profile without calling any AI model.
    """
    raw = _clean_command(command)
    normalized = raw
    lower = _lower_without_terminal_punctuation(raw)
    constraints = _extract_constraints(raw)

    if not raw:
        return _profile(
            raw=raw,
            normalized=normalized,
            summary="Empty command",
            intent="empty",
            constraints=constraints,
            complexity_hint="clarify",
            ambiguous=True,
        )

    if lower in _CONTEXT_COMMANDS:
        return _profile(
            raw=raw,
            normalized=normalized,
            summary="Resolve a reference from recent session context",
            intent="context_reference",
            actions=("resolve_context",),
            constraints=constraints,
            needs_context=True,
            complexity_hint="instant",
            deterministic=True,
        )

    if lower in {"exit", "quit", "goodbye", "stop jarvis"}:
        return _profile(
            raw=raw,
            normalized="Exit Jarvis",
            summary="Close Jarvis",
            intent="exit",
            actions=("exit",),
            constraints=constraints,
            complexity_hint="instant",
            deterministic=True,
        )

    if (
        "permanently delete" in lower
        or (
            "delete" in lower
            and any(
                term in lower
                for term in (
                    "windows folder",
                    "windows directory",
                    "system32",
                    "program files",
                )
            )
        )
    ):
        return _profile(
            raw=raw,
            normalized=raw,
            summary="Block a protected or permanent deletion request",
            intent="blocked_unsafe",
            actions=("blocked",),
            constraints=constraints,
            risk_level="high",
            complexity_hint="blocked",
            deterministic=True,
        )

    if _is_code_generation_request(lower):
        return _profile(
            raw=raw,
            normalized=raw,
            summary="Generate or debug programming code",
            intent="heavy_reasoning",
            actions=("write_code",),
            constraints=constraints,
            complexity_hint="heavy",
        )

    if _is_heavy_request(lower):
        actions: list[str] = []
        if any(term in lower for term in ("organize", "reorganize", "classify")):
            actions.append("batch_file_organization")
        if "compare" in lower:
            actions.append("compare_documents")
        if "summarize" in lower:
            actions.append("summarize_documents")
        if "debug" in lower:
            actions.append("debug_code")
        if "analyze" in lower:
            actions.append("analyze_documents")

        return _profile(
            raw=raw,
            normalized=raw,
            summary="Provide complex reasoning, code, comparison, or organization advice",
            intent="heavy_reasoning",
            actions=tuple(actions) or ("reasoning",),
            constraints=constraints,
            complexity_hint="heavy",
        )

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
        should_open = lower.endswith("and open it")
        actions = (
            ("create_folder", "open_path")
            if should_open
            else ("create_folder",)
        )
        return _profile(
            raw=raw,
            normalized=(
                f"Create folder {path}. Open it."
                if should_open
                else f"Create folder {path}."
            ),
            summary="Create a user folder" + (" and open it" if should_open else ""),
            intent="create_folder_workflow",
            actions=actions,
            entities={"path": path},
            constraints=constraints,
            risk_level="medium",
            complexity_hint="instant",
            deterministic=True,
        )

    delete_from_root = re.match(
        r"^delete (.+?) (?:on|from) (?:my )?"
        r"(desktop|documents|downloads)$",
        raw,
        flags=re.IGNORECASE,
    )
    if delete_from_root:
        item = delete_from_root.group(1).strip(" ,")
        root = delete_from_root.group(2).title()
        path = f"{root}/{item}"
        return _profile(
            raw=raw,
            normalized=f"Send {path} to the Recycle Bin.",
            summary="Delete an item through the Recycle Bin",
            intent="delete_file",
            actions=("delete_to_recycle_bin",),
            entities={"path": path},
            constraints=constraints,
            risk_level="medium",
            complexity_hint="instant",
            deterministic=True,
        )

    move_match = re.match(
        r"^move (.+?) to (.+?)(?:,\s*but .+)?$",
        raw,
        flags=re.IGNORECASE,
    )
    if move_match:
        source = move_match.group(1).strip()
        destination = move_match.group(2).strip()
        if not _has_explicit_path(source):
            return _profile(
                raw=raw,
                normalized=raw,
                summary="Ask for the source folder of the file before moving it",
                intent="file_move_ambiguous",
                actions=("move_file",),
                entities={"source": source, "destination": destination},
                constraints=constraints,
                risk_level="medium",
                complexity_hint="clarify",
                ambiguous=True,
            )

    save_workflow = re.match(
        r"^(?:open|launch|start)\s+(.+?)[, ]+"
        r"(?:and\s+)?(?:type|write)\s+(.+?)[, ]+"
        r"(?:and\s+)?save (?:it )?as\s+(.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if save_workflow:
        app = save_workflow.group(1).strip(" ,")
        typed_text = save_workflow.group(2).strip(" ,")
        destination = save_workflow.group(3).strip(" ,")
        if not _has_explicit_path(destination):
            return _profile(
                raw=raw,
                normalized=raw,
                summary=f"Ask where to save {destination}",
                intent="save_location_missing",
                actions=("open_app", "type_text", "save_file"),
                entities={
                    "app": app,
                    "text": typed_text,
                    "destination": destination,
                },
                constraints=constraints,
                risk_level="medium",
                complexity_hint="clarify",
                ambiguous=True,
            )

    open_type_press = re.match(
        r"^(?:open|launch|start)\s+(.+?)[, ]+"
        r"(?:and\s+)?(?:type|write)\s+(.+?)[, ]+"
        r"(?:and\s+)?press\s+(.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if open_type_press:
        app = open_type_press.group(1).strip(" ,")
        typed_text = open_type_press.group(2).strip(" ,")
        keys = open_type_press.group(3).strip(" ,")
        return _profile(
            raw=raw,
            normalized=f'Open {app}. Type "{typed_text}". Press {keys}.',
            summary=f"Open {app}, type text, and press a shortcut",
            intent="desktop_multi_action",
            actions=("open_app", "type_text", "hotkey"),
            entities={"app": app, "text": typed_text, "keys": keys},
            constraints=constraints,
            complexity_hint="instant",
            deterministic=True,
        )

    open_and_type = re.match(
        r"^(?:open|launch|start)\s+(.+?)\s+"
        r"(?:and then|and|then)\s+(?:type|write)\s+(.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if open_and_type:
        app = open_and_type.group(1).strip(" ,")
        typed_text = open_and_type.group(2).strip()
        # A later save/move/etc. means this is not only open + type.
        if not re.search(
            r"[,;]\s*(?:and\s+)?(?:save|move|copy|rename|delete|close|press|search)\b",
            typed_text,
            flags=re.IGNORECASE,
        ):
            return _profile(
                raw=raw,
                normalized=f'Open {app}. Type "{typed_text}".',
                summary=f"Open {app} and type provided text",
                intent="desktop_multi_action",
                actions=("open_app", "type_text"),
                entities={"app": app, "text": typed_text},
                constraints=constraints,
                complexity_hint="instant",
                deterministic=True,
            )

    youtube_match = re.match(
        r"^(?:search youtube for|search on youtube for|find on youtube|youtube)\s+(.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if youtube_match:
        query = youtube_match.group(1).strip()
        is_reference = query.lower() in {"it", "that", "this"}
        return _profile(
            raw=raw,
            normalized=f"Search YouTube for: {query}",
            summary="Search YouTube",
            intent="youtube_search",
            actions=("youtube_search",),
            entities={"query": query},
            constraints=constraints,
            complexity_hint="instant",
            deterministic=not is_reference,
            ambiguous=is_reference,
            needs_context=is_reference,
        )

    google_match = re.match(
        r"^(?:search google for|search for|look up|google)\s+(.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if google_match:
        query = google_match.group(1).strip()
        is_reference = query.lower() in {"it", "that", "this"}
        return _profile(
            raw=raw,
            normalized=f"Search Google for: {query}",
            summary="Search Google",
            intent="web_search",
            actions=("web_search",),
            entities={"query": query},
            constraints=constraints,
            complexity_hint="instant",
            deterministic=not is_reference,
            ambiguous=is_reference,
            needs_context=is_reference,
        )

    screenshot_match = re.match(
        r"^take (?:a )?screenshot(?: to (.+))?$",
        raw,
        flags=re.IGNORECASE,
    )
    if screenshot_match:
        destination = (screenshot_match.group(1) or "").strip()
        return _profile(
            raw=raw,
            normalized=(
                f"Take a screenshot and save it to {destination}"
                if destination
                else "Take a screenshot"
            ),
            summary="Capture the screen",
            intent="screenshot",
            actions=("screenshot",),
            entities=({"destination": destination} if destination else {}),
            constraints=constraints,
            complexity_hint="instant",
            deterministic=True,
        )

    type_match = re.match(r"^type\s+(.+)$", raw, flags=re.IGNORECASE)
    if type_match:
        typed_text = type_match.group(1)
        return _profile(
            raw=raw,
            normalized=f'Type "{typed_text}".',
            summary="Type provided text",
            intent="type_text",
            actions=("type_text",),
            entities={"text": typed_text},
            constraints=constraints,
            complexity_hint="instant",
            deterministic=True,
        )

    write_match = re.match(r"^write\s+(.+)$", raw, flags=re.IGNORECASE)
    if write_match:
        typed_text = write_match.group(1)
        return _profile(
            raw=raw,
            normalized=f'Type "{typed_text}".',
            summary="Type provided literal text",
            intent="type_text",
            actions=("type_text",),
            entities={"text": typed_text},
            constraints=constraints,
            complexity_hint="instant",
            deterministic=True,
        )

    press_match = re.match(r"^press\s+(.+)$", raw, flags=re.IGNORECASE)
    if press_match:
        keys = press_match.group(1).strip()
        return _profile(
            raw=raw,
            normalized=f"Press {keys}",
            summary="Press a keyboard key or shortcut",
            intent="keyboard_shortcut",
            actions=("hotkey",),
            entities={"keys": keys},
            constraints=constraints,
            complexity_hint="instant",
            deterministic=True,
        )

    simple_file_patterns: tuple[tuple[str, str, str, str], ...] = (
        (r"^(?:list|show) files in (.+)$", "list_files", "List folder contents", "path"),
        (r"^open folder (.+)$", "open_path", "Open a folder", "path"),
        (r"^read file (.+)$", "read_file", "Read a file", "path"),
        (r"^file info (?:for )?(.+)$", "file_info", "Show file information", "path"),
        (r"^create folder (.+)$", "create_folder", "Create a folder", "path"),
    )
    for pattern, action, summary, entity_name in simple_file_patterns:
        match = re.match(pattern, raw, flags=re.IGNORECASE)
        if match:
            value = match.group(1).strip()
            return _profile(
                raw=raw,
                normalized=f"{summary}: {value}",
                summary=summary,
                intent=action,
                actions=(action,),
                entities={entity_name: value},
                constraints=constraints,
                complexity_hint="instant",
                deterministic=True,
            )

    scroll_match = re.match(
        r"^scroll (up|down)(?: (\d+))?$",
        raw,
        flags=re.IGNORECASE,
    )
    if scroll_match:
        direction = scroll_match.group(1).lower()
        amount = scroll_match.group(2) or "5"
        return _profile(
            raw=raw,
            normalized=f"Scroll {direction} {amount}",
            summary="Scroll the active window",
            intent="scroll",
            actions=("scroll",),
            entities={"direction": direction, "amount": amount},
            constraints=constraints,
            complexity_hint="instant",
            deterministic=True,
        )

    open_match = re.match(
        r"^(?:open|launch|start)\s+(.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if open_match:
        target = open_match.group(1).strip()
        target_lower = target.lower()

        if target_lower in {"it", "that", "this"}:
            return _profile(
                raw=raw,
                normalized=raw,
                summary="Open a recently referenced item",
                intent="context_reference",
                actions=("resolve_context",),
                constraints=constraints,
                needs_context=True,
                complexity_hint="instant",
                deterministic=True,
            )

        has_more_actions = (
            "," in target
            or ";" in target
            or re.search(
                r"\b(?:and then|then|and)\s+"
                r"(?:type|write|save|move|copy|rename|delete|close|search|press)\b",
                target,
                flags=re.IGNORECASE,
            )
        )
        if not has_more_actions:
            return _profile(
                raw=raw,
                normalized=f"Open {target}",
                summary=f"Open application {target}",
                intent="open_application",
                actions=("open_app",),
                entities={"app": target},
                constraints=constraints,
                complexity_hint="instant",
                deterministic=True,
            )

    if lower.startswith(_GREETING_PREFIXES):
        return _profile(
            raw=raw,
            normalized=raw,
            summary="Respond to a greeting or assistant question",
            intent="greeting",
            actions=("respond",),
            constraints=constraints,
            complexity_hint="simple_chat",
        )

    if lower.startswith(_QUESTION_PREFIXES) or raw.rstrip().endswith("?"):
        return _profile(
            raw=raw,
            normalized=raw,
            summary="Answer a general conversational question",
            intent="general_question",
            actions=("respond",),
            constraints=constraints,
            complexity_hint="simple_chat",
        )

    if any(phrase in lower for phrase in _HEAVY_PHRASES):
        actions: list[str] = []
        if any(term in lower for term in ("organize", "reorganize", "classify")):
            actions.append("batch_file_organization")
        if "compare" in lower:
            actions.append("compare_documents")
        if "summarize" in lower:
            actions.append("summarize_documents")
        if any(term in lower for term in ("write code", "write a program", "build an app")):
            actions.append("write_code")
        if "debug" in lower:
            actions.append("debug_code")
        if "analyze" in lower:
            actions.append("analyze_documents")

        return _profile(
            raw=raw,
            normalized=raw,
            summary="Perform a complex reasoning or bulk-work task",
            intent="heavy_reasoning",
            actions=tuple(actions) or ("reasoning",),
            constraints=constraints,
            complexity_hint="heavy",
        )

    lower_words = lower.split()
    first_word = lower_words[0] if lower_words else ""
    desktop_like = (
        first_word in _DESKTOP_VERBS
        or any(term in lower for term in _FILE_TERMS)
    )

    if desktop_like:
        return _profile(
            raw=raw,
            normalized=raw,
            summary="Interpret a desktop or file-management command",
            intent="desktop_command",
            actions=("plan_desktop_actions",),
            constraints=constraints,
            complexity_hint="medium",
        )

    return _profile(
        raw=raw,
        normalized=raw,
        summary="Interpret an unclassified request",
        intent="unknown",
        actions=("interpret_request",),
        constraints=constraints,
        complexity_hint="medium",
        ambiguous=len(lower_words) <= 2,
    )
