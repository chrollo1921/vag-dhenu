"""Download the Vāgdhenu weights from Hugging Face into models/ (≈1.5 GB).

    python scripts/download_weights.py            # recommended voice + vocoder
    python scripts/download_weights.py --all      # also the fallback voice
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from huggingface_hub import hf_hub_download  # noqa: E402

from vagdhenu_app import engine as E  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--all", action="store_true", help="also fetch the fallback (arm-A) voice")
a = ap.parse_args()

files = [E.VOICES["Steered voice (recommended)"], E.VOCODER_FILE]
if a.all:
    files.append(E.VOICES["Arm-A voice (fallback)"])
os.makedirs(E.MODELS_DIR, exist_ok=True)
for f in files:
    print("↓", f, flush=True)
    hf_hub_download(E.HF_REPO, f, local_dir=E.MODELS_DIR)
print("✓ weights in", E.MODELS_DIR)
