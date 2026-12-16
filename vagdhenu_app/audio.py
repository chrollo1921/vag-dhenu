"""Saving, joining and packaging rendered audio."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import zipfile

import numpy as np
import soundfile as sf

FORMATS = {"WAV": "wav", "FLAC": "flac", "MP3": "mp3"}


def slugify(name: str, default: str = "chant") -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return s[:60] or default


def render_key(text: str, meter: str, settings: dict) -> str:
    """Stable id for one verse + settings, so a re-run reuses audio that is already on disk."""
    blob = json.dumps({"text": text, "meter": meter, **settings}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:12]


def write_audio(path: str, audio: np.ndarray, sr: int) -> str:
    """Write audio; the format follows the extension. MP3 needs libsndfile >= 1.1 (bundled with
    recent soundfile wheels); if it is not available we fall back to WAV and return that path."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    try:
        sf.write(path, audio, sr)
        return path
    except Exception:
        if not path.lower().endswith(".wav"):
            wav = os.path.splitext(path)[0] + ".wav"
            sf.write(wav, audio, sr)
            return wav
        raise


def read_audio(path: str) -> tuple[int, np.ndarray]:
    audio, sr = sf.read(path, dtype="float32")
    return sr, audio


def to_bytes(audio: np.ndarray, sr: int, fmt: str = "wav") -> bytes:
    buf = io.BytesIO()
    sf.write(buf, audio, sr, format=fmt.upper())
    return buf.getvalue()


def join(clips: list[np.ndarray], sr: int, gap_s: float = 1.0) -> np.ndarray:
    """Concatenate verses with `gap_s` seconds of silence between them."""
    if not clips:
        return np.zeros(0, dtype=np.float32)
    gap = np.zeros(int(max(gap_s, 0) * sr), dtype=np.float32)
    parts = []
    for i, c in enumerate(clips):
        if i:
            parts.append(gap)
        parts.append(np.asarray(c, dtype=np.float32))
    out = np.concatenate(parts)
    peak = float(np.abs(out).max()) if out.size else 0.0
    return out / peak * 0.97 if peak > 1.0 else out


def zip_files(paths: list[str], extra: dict[str, bytes] | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in paths:
            z.write(p, os.path.basename(p))
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return buf.getvalue()
