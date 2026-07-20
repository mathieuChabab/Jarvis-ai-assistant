from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from datetime import datetime
import json
import os
from pathlib import Path
import re
import threading
import time
import traceback
import uuid
from typing import Any, Iterator

_CURRENT_TRACE: ContextVar["CommandTrace | None"] = ContextVar(
    "jarvis_current_trace", default=None
)

_SENSITIVE_KEYS = (
    "password", "passwd", "secret", "token", "api_key",
    "apikey", "authorization", "credit_card", "card_number", "cvv",
)
_SECRET_PATTERN = re.compile(
    r"(?i)\b(password|passwd|api[_ -]?key|token|secret)\s*[:=]\s*\S+"
)
_LONG_NUMBER_PATTERN = re.compile(r"\b\d{13,19}\b")


def _safe(value: Any, *, key: str = "") -> Any:
    if any(part in key.lower() for part in _SENSITIVE_KEYS):
        return "[REDACTED]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, str):
        value = _SECRET_PATTERN.sub(r"\1=[REDACTED]", value)
        value = _LONG_NUMBER_PATTERN.sub("[REDACTED_NUMBER]", value)
        return value[:2000]
    if isinstance(value, dict):
        return {str(k): _safe(v, key=str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_safe(item) for item in value]
    return str(value)[:2000]


@dataclass
class TraceEvent:
    trace_id: str
    timestamp: str
    stage: str
    status: str
    duration_ms: float | None = None
    details: dict[str, Any] = field(default_factory=dict)
    error_type: str | None = None
    error_message: str | None = None
    file: str | None = None
    line: int | None = None


class StageSpan:
    def __init__(
        self,
        trace: "CommandTrace",
        stage: str,
        details: dict[str, Any],
    ) -> None:
        self.trace = trace
        self.stage = stage
        self.details = dict(details)
        self.started = time.perf_counter()

    def add(self, **details: Any) -> None:
        self.details.update(details)


class CommandTrace:
    def __init__(
        self,
        manager: "DiagnosticsManager",
        trace_id: str,
        input_mode: str,
    ) -> None:
        self.manager = manager
        self.trace_id = trace_id
        self.input_mode = input_mode
        self.command: str | None = None
        self.route: str | None = None
        self.model: str | None = None
        self.started_at = datetime.now().astimezone()
        self.started_perf = time.perf_counter()
        self.events: list[TraceEvent] = []
        self.failed_stage: str | None = None
        self._finished = False
        self.record("command", "START", details={"input_mode": input_mode})

    def set_command(self, command: str) -> None:
        self.command = command
        self.record(
            "input",
            "OK",
            details={"input_mode": self.input_mode, "command": command},
        )

    def set_route(self, route: str, *, model: str | None = None) -> None:
        self.route = route
        self.model = model
        self.record(
            "route_selection",
            "OK",
            details={"route": route, "model": model},
        )

    def record(
        self,
        stage: str,
        status: str,
        *,
        duration_ms: float | None = None,
        details: dict[str, Any] | None = None,
        exc: BaseException | None = None,
    ) -> TraceEvent:
        error_type = error_message = filename = None
        line = None

        if exc is not None:
            error_type = type(exc).__name__
            error_message = str(exc)
            tb = traceback.extract_tb(exc.__traceback__)
            if tb:
                final = tb[-1]
                filename = final.filename
                line = final.lineno

        event = TraceEvent(
            trace_id=self.trace_id,
            timestamp=datetime.now().astimezone().isoformat(
                timespec="milliseconds"
            ),
            stage=stage,
            status=status,
            duration_ms=(
                round(duration_ms, 2)
                if duration_ms is not None
                else None
            ),
            details=_safe(details or {}),
            error_type=error_type,
            error_message=_safe(error_message) if error_message else None,
            file=filename,
            line=line,
        )
        self.events.append(event)
        self.manager.write_event(event)

        if self.manager.detailed_console or status in {
            "ERROR", "CANCELLED", "WARNING"
        }:
            self.manager.print_event(event)

        if status in {"ERROR", "CANCELLED"}:
            self.failed_stage = stage
            self._write_failure(event)

        return event

    def _write_failure(self, event: TraceEvent) -> None:
        self.manager.write_json(
            self.manager.last_failure_path,
            {
                "trace_id": self.trace_id,
                "command": _safe(self.command),
                "input_mode": self.input_mode,
                "route": self.route,
                "model": self.model,
                "failed_stage": event.stage,
                "status": event.status,
                "duration_ms": event.duration_ms,
                "error_type": event.error_type,
                "error_message": event.error_message,
                "file": event.file,
                "line": event.line,
                "timestamp": event.timestamp,
                "events": [asdict(item) for item in self.events],
            },
        )

    def record_unhandled(
        self,
        exc: BaseException,
        *,
        stage: str = "error_handler",
    ) -> None:
        if self.failed_stage is not None:
            return
        status = (
            "CANCELLED"
            if type(exc).__name__ == "CommandCancelled"
            else "ERROR"
        )
        self.record(stage, status, exc=exc)

    def finish(self, status: str = "OK") -> None:
        if self._finished:
            return
        self._finished = True
        duration_ms = (time.perf_counter() - self.started_perf) * 1000
        if self.failed_stage and status == "OK":
            status = "ERROR"

        self.record(
            "command",
            status,
            duration_ms=duration_ms,
            details={
                "route": self.route,
                "model": self.model,
                "failed_stage": self.failed_stage,
            },
        )
        self.manager.write_json(
            self.manager.last_trace_path,
            {
                "trace_id": self.trace_id,
                "command": _safe(self.command),
                "input_mode": self.input_mode,
                "route": self.route,
                "model": self.model,
                "status": status,
                "failed_stage": self.failed_stage,
                "duration_ms": round(duration_ms, 2),
                "started_at": self.started_at.isoformat(),
                "events": [asdict(item) for item in self.events],
            },
        )


class DiagnosticsManager:
    def __init__(
        self,
        *,
        project_dir: Path,
        detailed_console: bool = True,
    ) -> None:
        self.project_dir = Path(project_dir).resolve()
        self.logs_dir = self.project_dir / "logs"
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.detailed_console = detailed_console
        self._lock = threading.Lock()
        self._counter = 0
        self._token = None

        date_text = datetime.now().strftime("%Y-%m-%d")
        self.text_log_path = self.logs_dir / f"jarvis-{date_text}.log"
        self.jsonl_log_path = self.logs_dir / f"jarvis-{date_text}.jsonl"
        self.last_failure_path = self.logs_dir / "last_failure.json"
        self.last_trace_path = self.logs_dir / "last_trace.json"

    def start_trace(self, *, input_mode: str) -> CommandTrace:
        with self._lock:
            self._counter += 1
            sequence = self._counter
        trace_id = (
            datetime.now().strftime("%H%M%S")
            + f"-{sequence:04d}-"
            + uuid.uuid4().hex[:4]
        )
        trace = CommandTrace(self, trace_id, input_mode)
        self._token = _CURRENT_TRACE.set(trace)
        return trace

    def end_trace(self) -> None:
        if self._token is not None:
            try:
                _CURRENT_TRACE.reset(self._token)
            except Exception:
                _CURRENT_TRACE.set(None)
            self._token = None
        else:
            _CURRENT_TRACE.set(None)

    def write_event(self, event: TraceEvent) -> None:
        payload = json.dumps(
            asdict(event), ensure_ascii=False, separators=(",", ":")
        )
        readable = self.format_event(event)
        with self._lock:
            with self.jsonl_log_path.open("a", encoding="utf-8") as handle:
                handle.write(payload + "\n")
            with self.text_log_path.open("a", encoding="utf-8") as handle:
                handle.write(readable + "\n")

    def write_json(self, path: Path, payload: dict[str, Any]) -> None:
        temporary = path.with_suffix(path.suffix + ".tmp")
        with self._lock:
            temporary.write_text(
                json.dumps(
                    _safe(payload),
                    indent=2,
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            temporary.replace(path)

    def format_event(self, event: TraceEvent) -> str:
        duration = (
            f" {event.duration_ms:8.2f} ms"
            if event.duration_ms is not None
            else ""
        )
        details = (
            " " + json.dumps(
                event.details,
                ensure_ascii=False,
                separators=(",", ":"),
            )
            if event.details
            else ""
        )
        error = ""
        if event.error_type or event.error_message:
            location = (
                f" at {event.file}:{event.line}"
                if event.file and event.line
                else ""
            )
            error = (
                f" {event.error_type}: {event.error_message}{location}"
            )
        return (
            f"[TRACE {event.trace_id}] "
            f"{event.stage:<22} {event.status:<9}"
            f"{duration}{details}{error}"
        )

    def print_event(self, event: TraceEvent) -> None:
        print(self.format_event(event))


DIAGNOSTICS = DiagnosticsManager(
    project_dir=Path(__file__).resolve().parent,
    detailed_console=(
        os.environ.get(
            "JARVIS_DIAGNOSTICS_DETAILED", "1"
        ).strip().lower()
        not in {"0", "false", "no", "off"}
    ),
)


def current_trace() -> CommandTrace | None:
    return _CURRENT_TRACE.get()


@contextmanager
def trace_stage(stage: str, **details: Any) -> Iterator[StageSpan]:
    trace = current_trace()
    if trace is None:
        class _NullSpan:
            def add(self, **_: Any) -> None:
                return None
        yield _NullSpan()  # type: ignore[misc]
        return

    span = StageSpan(trace, stage, details)
    trace.record(stage, "START", details=details)
    try:
        yield span
    except BaseException as exc:
        duration_ms = (time.perf_counter() - span.started) * 1000
        status = (
            "CANCELLED"
            if type(exc).__name__ == "CommandCancelled"
            else "ERROR"
        )
        trace.record(
            stage,
            status,
            duration_ms=duration_ms,
            details=span.details,
            exc=exc,
        )
        raise
    else:
        duration_ms = (time.perf_counter() - span.started) * 1000
        trace.record(
            stage,
            "OK",
            duration_ms=duration_ms,
            details=span.details,
        )
