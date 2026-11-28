"""openWakeWord: a free, open-source wake-word engine (code Apache-2.0).

Detection runs on the user's device (browser via ONNX Runtime Web, or the Windows agent), so
audio never leaves it until the wake word is heard. The server only hosts the model files:

- two shared feature models (melspectrogram.onnx, embedding_model.onnx), and
- one small model per wake phrase. openWakeWord ships pre-trained "hey jarvis", "alexa",
  "hey mycroft" and "hey rhasspy". Those pre-trained models are licensed CC BY-NC-SA 4.0
  (non-commercial use only). A model for the assistant's own name ("hey mira") can be trained
  for free with openWakeWord's training notebook and uploaded per user.

Fetch the shared and pre-trained files once with:  python -m app.cli fetch-wake-models
"""

from __future__ import annotations

import urllib.request
from pathlib import Path

from app.core.config import Settings

RELEASE = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1"
RUNTIME = ("melspectrogram", "embedding_model")
BUILTIN = {
    "hey_jarvis": ("Hey Jarvis", "hey_jarvis_v0.1.onnx"),
    "alexa": ("Alexa", "alexa_v0.1.onnx"),
    "hey_mycroft": ("Hey Mycroft", "hey_mycroft_v0.1.onnx"),
    "hey_rhasspy": ("Hey Rhasspy", "hey_rhasspy_v0.1.onnx"),
}
LICENSE_NOTE = (
    "Built-in wake words are openWakeWord's pre-trained models, licensed CC BY-NC-SA 4.0 "
    "(non-commercial use only). For your assistant's own name, train a free custom model with "
    "openWakeWord's notebook and upload the .onnx file."
)
MAX_MODEL_BYTES = 5 * 1024 * 1024


def models_dir(settings: Settings) -> Path:
    return Path(settings.data_dir) / "openwakeword"


def runtime_file(settings: Settings, name: str) -> Path:
    return models_dir(settings) / f"{name}.onnx"


def runtime_ready(settings: Settings) -> bool:
    return all(runtime_file(settings, n).is_file() for n in RUNTIME)


def builtin_file(settings: Settings, model_id: str) -> Path | None:
    entry = BUILTIN.get(model_id)
    if entry is None:
        return None
    p = models_dir(settings) / entry[1]
    return p if p.is_file() else None


def looks_like_onnx(data: bytes) -> bool:
    """Cheap sanity check: an ONNX file is a protobuf ModelProto that starts with field 1
    (ir_version, varint tag 0x08). Detection itself runs sandboxed on the device."""
    return 1024 < len(data) <= MAX_MODEL_BYTES and data[0] == 0x08 and 3 <= data[1] <= 20


def fetch(settings: Settings, include_builtin: bool = True) -> list[str]:
    target = models_dir(settings)
    target.mkdir(parents=True, exist_ok=True)
    names = [f"{n}.onnx" for n in RUNTIME]
    if include_builtin:
        names += [f for _, f in BUILTIN.values()]
    fetched = []
    for name in names:
        dest = target / name
        if dest.is_file() and dest.stat().st_size > 0:
            continue
        tmp = dest.with_suffix(".part")
        with urllib.request.urlopen(f"{RELEASE}/{name}", timeout=60) as r, open(tmp, "wb") as f:  # noqa: S310 - fixed https URL
            while chunk := r.read(65536):
                f.write(chunk)
        tmp.replace(dest)
        fetched.append(name)
    return fetched
