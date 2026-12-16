"""Thin wrapper around the upstream Vāgdhenu renderer (github.com/prathoshap/vagdhenu).

The upstream repo is cloned by scripts/setup.sh into third_party/vagdhenu (pinned commit) and
NVIDIA BigVGAN into third_party/BigVGAN. Weights come from the Hugging Face repo
prathoshap/vagdhenu. Nothing heavy (torch, f5_tts, bigvgan) is imported until a model is loaded,
so the UI and the text tools work even before the model is installed.

Paths can be overridden with environment variables:
    VAGDHENU_SRC      upstream src/ folder             (default third_party/vagdhenu/src)
    VAGDHENU_BIGVGAN  BigVGAN repo folder              (default third_party/BigVGAN)
    VAGDHENU_MODELS   folder holding the weight files  (default models/)
    VAGDHENU_HF       Hugging Face weights repo        (default prathoshap/vagdhenu)
    VAGDHENU_MLX_MODEL converted Apple-silicon weights (default third_party/vagdhenu/models/mlx)
"""
from __future__ import annotations

import importlib.util
import json
import os
import platform
import sys
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPSTREAM_SRC = os.environ.get("VAGDHENU_SRC", os.path.join(ROOT, "third_party", "vagdhenu", "src"))
BIGVGAN_DIR = os.environ.get("VAGDHENU_BIGVGAN", os.path.join(ROOT, "third_party", "BigVGAN"))
MODELS_DIR = os.environ.get("VAGDHENU_MODELS", os.path.join(ROOT, "models"))
HF_REPO = os.environ.get("VAGDHENU_HF", "prathoshap/vagdhenu")
BANK_PATH = os.path.join(UPSTREAM_SRC, "reference_bank", "bank.json")
# Apple-silicon (MLX) weights, produced by the upstream scripts/setup_mlx.sh
MLX_DIR = os.environ.get("VAGDHENU_MLX_MODEL",
                         os.path.join(os.path.dirname(UPSTREAM_SRC), "models", "mlx"))

VOICES = {
    "Steered voice (recommended)": "voice_steer_ema_2026-06-17.pt",
    "Arm-A voice (fallback)": "voice_armA_ema_2026-06-11.pt",
}
VOCODER_FILE = "voc_bigvgan_EMA_2026-06-11.pth"
VOCAB_FILE = "vocab.txt"
SAMPLE_RATE = 24000

# Meter used when auto-detection can't classify a verse (same choice as upstream).
FALLBACK_METER = "vasantatilaka"


def _add_paths():
    for p in (UPSTREAM_SRC, BIGVGAN_DIR):
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)


# ── environment checks ─────────────────────────────────────────────────────────────────────
@dataclass
class SetupStatus:
    upstream: bool
    bigvgan: bool
    weights: dict = field(default_factory=dict)  # filename -> present locally
    torch: bool = False
    cuda: bool = False
    gpu_name: str = ""
    mlx: bool = False
    f5_tts: bool = False

    @property
    def ready(self) -> bool:
        return self.upstream and (self.mlx or (self.torch and self.f5_tts and self.bigvgan))

    def problems(self) -> list[str]:
        out = []
        if not self.upstream:
            out.append(f"Upstream Vāgdhenu code not found at `{UPSTREAM_SRC}`. Run `bash scripts/setup.sh`.")
        if not self.mlx:
            if not self.torch:
                out.append("PyTorch is not installed. Run `bash scripts/setup.sh`.")
            if not self.f5_tts:
                out.append("IndicF5 (`f5_tts`) is not installed. Run `bash scripts/setup.sh`.")
            if not self.bigvgan:
                out.append(f"NVIDIA BigVGAN not found at `{BIGVGAN_DIR}`. Run `bash scripts/setup.sh`.")
        missing = [f for f, ok in self.weights.items() if not ok]
        if missing:
            out.append("Weights not downloaded yet (they will be fetched from Hugging Face on first "
                       "load): " + ", ".join(f"`{m}`" for m in missing))
        return out


def check_setup() -> SetupStatus:
    s = SetupStatus(
        upstream=os.path.exists(os.path.join(UPSTREAM_SRC, "render_core.py")),
        bigvgan=os.path.exists(os.path.join(BIGVGAN_DIR, "bigvgan.py")),
    )
    s.weights = {f: os.path.exists(os.path.join(MODELS_DIR, f))
                 for f in [VOICES["Steered voice (recommended)"], VOCODER_FILE]}
    s.torch = importlib.util.find_spec("torch") is not None
    s.f5_tts = importlib.util.find_spec("f5_tts") is not None
    if s.torch:
        try:
            import torch

            s.cuda = torch.cuda.is_available()
            if s.cuda:
                s.gpu_name = torch.cuda.get_device_name(0)
        except Exception:
            pass
    s.mlx = platform.system() == "Darwin" and importlib.util.find_spec("mlx") is not None
    return s


def available_backends(status: SetupStatus) -> list[str]:
    out = []
    if status.cuda:
        out.append("cuda")
    if status.mlx and os.path.isdir(MLX_DIR):
        out.append("mlx")
    if status.torch:
        out.append("cpu")
    return out or ["cuda"]


# ── meters ─────────────────────────────────────────────────────────────────────────────────
def load_bank() -> dict:
    if not os.path.exists(BANK_PATH):
        return {}
    with open(BANK_PATH, encoding="utf-8") as f:
        return json.load(f)


def meter_names(bank: dict | None = None) -> list[str]:
    """Pretty meter names from the reference bank, most common first."""
    bank = load_bank() if bank is None else bank
    names = [k for k, v in bank.items() if not k.startswith("_") and isinstance(v, dict) and "wav" in v]
    preferred = [m for m in ("anuṣṭubh", "upajāti", "śārdūlavikrīḍita", "vasantatilakā") if m in names]
    return preferred + [m for m in names if m not in preferred]


def _alias_map(bank: dict) -> dict:
    alias = {}
    for k, v in bank.items():
        if k.startswith("_") or not isinstance(v, dict) or "wav" not in v:
            continue
        alias[k.lower()] = k
        alias[v["wav"].replace(".wav", "").lower()] = k
    return alias


def detect_meter(text: str, bank: dict | None = None) -> tuple[str, bool]:
    """Auto-detect a verse's meter. Returns (pretty bank meter name, recognised?).
    Unrecognised verses get the upstream fallback meter. Text-only, no GPU needed."""
    bank = load_bank() if bank is None else bank
    alias = _alias_map(bank)
    fallback = alias.get(FALLBACK_METER) or (meter_names(bank) or [FALLBACK_METER])[0]
    if not os.path.exists(os.path.join(UPSTREAM_SRC, "chant_text.py")):
        return fallback, False
    _add_paths()
    try:
        from chant_text import detect_meter_key  # upstream, torch-free

        key = detect_meter_key(text)
    except Exception:
        key = ""
    name = alias.get((key or "").lower())
    return (name, True) if name else (fallback, False)


# ── model ──────────────────────────────────────────────────────────────────────────────────
def _weight(filename: str) -> str:
    local = os.path.join(MODELS_DIR, filename)
    if os.path.exists(local):
        return local
    from huggingface_hub import hf_hub_download

    os.makedirs(MODELS_DIR, exist_ok=True)
    return hf_hub_download(HF_REPO, filename, local_dir=MODELS_DIR)


class ChantEngine:
    """Loads the DiT + vocoders once; render() turns one verse into (sample_rate, float32 audio)."""

    def __init__(self, backend: str = "cuda", voice_file: str = VOICES["Steered voice (recommended)"],
                 nfe: int = 64, cfg: float = 3.0, speed: float = 0.90):
        _add_paths()
        self.backend = backend
        if backend == "mlx":
            from vagdhenu_mlx import Renderer  # upstream Apple-silicon port

            self._r = Renderer(MLX_DIR, nfe=nfe, cfg=cfg, speed=speed)
        else:
            from render_core import Renderer  # upstream torch renderer

            voice = _weight(voice_file)
            voc = _weight(VOCODER_FILE)
            bundled_vocab = os.path.join(UPSTREAM_SRC, "reference_bank", VOCAB_FILE)
            vocab = bundled_vocab if os.path.exists(bundled_vocab) else _weight(VOCAB_FILE)
            self._r = Renderer(voice, voc, BANK_PATH, device=backend, vocab_file=vocab,
                               speed=speed, nfe=nfe, cfg=cfg)

    def set_params(self, nfe: int, cfg: float, speed: float):
        self._r.nfe, self._r.cfg, self._r.speed = int(nfe), float(cfg), float(speed)

    def render(self, text: str, meter: str, seed: int = 60):
        return self._r.render_one(text, meter, seed=int(seed))
