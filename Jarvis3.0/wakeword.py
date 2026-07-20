from __future__ import annotations

import os
import threading
import time
from typing import Callable, Any

import numpy as np
import sounddevice as sd


class WakeWordUnavailable(RuntimeError):
    """Raised when the local wake-word engine cannot be initialized."""


class WakeWordListener:
    """
    Fully local openWakeWord microphone listener.

    The listener owns the microphone only while it is enabled. Calling pause()
    closes the microphone stream so Jarvis can record the actual command.
    """

    def __init__(
        self,
        on_detected: Callable[[], None],
        *,
        model_name: str = "hey jarvis",
        threshold: float = 0.50,
        vad_threshold: float = 0.0,
        sample_rate: int = 16_000,
        chunk_samples: int = 1_280,
        input_device: int | str | None = None,
    ) -> None:
        if not 0.0 < threshold <= 1.0:
            raise ValueError("Wake-word threshold must be between 0 and 1.")
        if not 0.0 <= vad_threshold <= 1.0:
            raise ValueError("VAD threshold must be between 0 and 1.")

        self.on_detected = on_detected
        self.model_name = model_name
        self.threshold = threshold
        self.vad_threshold = vad_threshold
        self.sample_rate = sample_rate
        self.chunk_samples = chunk_samples
        self.input_device = input_device

        self._stop_event = threading.Event()
        self._enabled_event = threading.Event()
        self._ready_event = threading.Event()
        self._stream_closed_event = threading.Event()
        self._stream_closed_event.set()

        self._thread: threading.Thread | None = None
        self._model: Any = None
        self._last_error: str | None = None
        self._available = False

    @property
    def available(self) -> bool:
        return self._available

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def wait_until_ready(self, timeout: float | None = None) -> bool:
        return self._ready_event.wait(timeout)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            self.resume()
            return

        self._stop_event.clear()
        self._enabled_event.set()
        self._ready_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="jarvis-wakeword",
            daemon=True,
        )
        self._thread.start()

    def pause(self, timeout: float = 1.5) -> None:
        """Pause detection and wait briefly for the microphone to be released."""
        self._enabled_event.clear()
        self._stream_closed_event.wait(timeout=max(0.0, timeout))

    def resume(self) -> None:
        if not self._stop_event.is_set():
            self._enabled_event.set()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop_event.set()
        self._enabled_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=max(0.0, timeout))

    def _load_model(self) -> Any:
        try:
            import openwakeword
            from openwakeword.model import Model
            from openwakeword.utils import download_models
        except ImportError as exc:
            raise WakeWordUnavailable(
                "openWakeWord is not installed. Run: "
                "python -m pip install openwakeword"
            ) from exc

        # One-time download. The utility skips files that already exist.
        try:
            download_models(["hey_jarvis"])
        except Exception as exc:
            raise WakeWordUnavailable(
                f"The local Hey Jarvis model could not be prepared: "
                f"{type(exc).__name__}: {exc}"
            ) from exc

        try:
            return Model(
                wakeword_models=[self.model_name],
                inference_framework="onnx",
                vad_threshold=self.vad_threshold,
            )
        except Exception as exc:
            raise WakeWordUnavailable(
                f"The Hey Jarvis ONNX model could not be loaded: "
                f"{type(exc).__name__}: {exc}"
            ) from exc

    def _prediction_score(self, prediction: dict[str, Any]) -> tuple[str, float]:
        candidates: list[tuple[str, float]] = []

        for name, raw_score in prediction.items():
            try:
                score = float(raw_score)
            except (TypeError, ValueError):
                continue

            normalized = str(name).lower().replace("_", " ")
            if "jarvis" in normalized:
                candidates.append((str(name), score))

        if not candidates:
            for name, raw_score in prediction.items():
                try:
                    candidates.append((str(name), float(raw_score)))
                except (TypeError, ValueError):
                    continue

        if not candidates:
            return self.model_name, 0.0

        return max(candidates, key=lambda item: item[1])

    def _run(self) -> None:
        try:
            print("[Wake word] Loading the fully local Hey Jarvis model...")
            self._model = self._load_model()
            self._available = True
            self._last_error = None
            print(
                f"[Wake word] Ready: say 'Hey Jarvis', pause, "
                f"then speak after the beep. Threshold={self.threshold:.2f}"
            )
        except Exception as exc:
            self._available = False
            self._last_error = str(exc)
            print(f"[Wake word] Disabled: {self._last_error}")
            self._ready_event.set()
            return

        self._ready_event.set()

        while not self._stop_event.is_set():
            if not self._enabled_event.wait(timeout=0.20):
                continue
            if self._stop_event.is_set():
                break

            detected = False
            self._stream_closed_event.clear()

            if hasattr(self._model, "reset"):
                try:
                    self._model.reset()
                except Exception:
                    pass

            try:
                with sd.InputStream(
                    samplerate=self.sample_rate,
                    channels=1,
                    dtype="int16",
                    blocksize=self.chunk_samples,
                    device=self.input_device,
                ) as stream:
                    self._last_error = None

                    while (
                        self._enabled_event.is_set()
                        and not self._stop_event.is_set()
                    ):
                        block, overflowed = stream.read(self.chunk_samples)
                        if overflowed:
                            print("[Wake word] Microphone overflow; continuing.")

                        audio = np.asarray(block[:, 0], dtype=np.int16)
                        prediction = self._model.predict(audio)
                        model_name, score = self._prediction_score(prediction)

                        if score >= self.threshold:
                            print(
                                f"[Wake word] Detected {model_name} "
                                f"with score {score:.3f}"
                            )
                            self._enabled_event.clear()
                            detected = True
                            break

            except sd.PortAudioError as exc:
                self._last_error = (
                    f"Microphone error: {type(exc).__name__}: {exc}"
                )
                print(f"[Wake word] {self._last_error}")
                time.sleep(1.0)
            except Exception as exc:
                self._last_error = (
                    f"Detection error: {type(exc).__name__}: {exc}"
                )
                print(f"[Wake word] {self._last_error}")
                time.sleep(0.5)
            finally:
                self._stream_closed_event.set()

            if detected and not self._stop_event.is_set():
                try:
                    self.on_detected()
                except Exception as exc:
                    print(
                        f"[Wake word] Activation callback failed: "
                        f"{type(exc).__name__}: {exc}"
                    )

        self._stream_closed_event.set()


def parse_input_device(value: str | None) -> int | str | None:
    if value is None:
        return None
    clean = value.strip()
    if not clean:
        return None
    try:
        return int(clean)
    except ValueError:
        return clean
