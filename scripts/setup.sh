#!/usr/bin/env bash
# One-time setup: model code, Python environment, dependencies and weights.
#
#   bash scripts/setup.sh            # auto-detects NVIDIA GPU / Apple silicon / CPU
#   TORCH=cpu bash scripts/setup.sh  # force a CPU-only torch (slow, but works without a GPU)
#   PYTHON=/path/to/python3.10 bash scripts/setup.sh
#
# If a conda env or virtualenv is already active it is used; otherwise .venv/ is created.
set -euo pipefail
cd "$(dirname "$0")/.."

UPSTREAM_REPO="https://github.com/prathoshap/vagdhenu.git"
UPSTREAM_COMMIT="8bd7733dd1aba6352235fe83eb3dfac322a343eb"   # tested with this app
BIGVGAN_REPO="https://github.com/NVIDIA/BigVGAN.git"

# ── python env ────────────────────────────────────────────────────────────────────────────
if [[ -n "${VIRTUAL_ENV:-}" || ( -n "${CONDA_PREFIX:-}" && "${CONDA_DEFAULT_ENV:-base}" != "base" ) ]]; then
  PY=python
  echo "→ using the active environment: $(command -v python)"
else
  PY_BOOT="${PYTHON:-$(command -v python3.10 || true)}"
  if [[ -z "$PY_BOOT" ]]; then
    echo "✗ Python 3.10 not found. The model stack is validated on 3.10. Either:"
    echo "    conda create -n vagdhenu python=3.10 -y && conda activate vagdhenu && bash scripts/setup.sh"
    echo "  or set PYTHON=/path/to/python3.10"
    exit 1
  fi
  [[ -d .venv ]] || "$PY_BOOT" -m venv .venv
  # shellcheck disable=SC1091
  source .venv/bin/activate
  PY=python
  echo "→ using .venv ($($PY --version))"
fi
$PY -m pip install -q -U pip wheel

# ── upstream model code (pinned) + BigVGAN ────────────────────────────────────────────────
mkdir -p third_party
if [[ ! -d third_party/vagdhenu/.git ]]; then
  git clone "$UPSTREAM_REPO" third_party/vagdhenu
fi
git -C third_party/vagdhenu fetch -q origin "$UPSTREAM_COMMIT" || git -C third_party/vagdhenu fetch -q origin
git -C third_party/vagdhenu checkout -q "$UPSTREAM_COMMIT"
[[ -d third_party/BigVGAN/.git ]] || git clone -q --depth 1 "$BIGVGAN_REPO" third_party/BigVGAN

# ── model stack ───────────────────────────────────────────────────────────────────────────
TORCH="${TORCH:-auto}"
if [[ "$TORCH" == "auto" ]]; then
  if [[ "$(uname -s)" == "Darwin" && "$(uname -m)" == "arm64" ]]; then TORCH=mlx
  elif command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then TORCH=cu121
  else TORCH=cpu; fi
fi
echo "→ model backend: $TORCH"

case "$TORCH" in
  mlx)
    (cd third_party/vagdhenu && $PY -m pip install -q -r requirements-mlx.txt huggingface_hub && bash scripts/setup_mlx.sh)
    ;;
  cu121)
    $PY -m pip install -q -r third_party/vagdhenu/requirements.txt
    # IndicF5 / x-transformers pull in a newer torch, whose torchaudio.load needs TorchCodec and
    # breaks the renderer. Re-pin the validated torch AFTER the upstream requirements.
    $PY -m pip install -q torch==2.4.1 torchaudio==2.4.1 --index-url https://download.pytorch.org/whl/cu121
    ;;
  cpu)
    $PY -m pip install -q -r third_party/vagdhenu/requirements.txt
    # IndicF5 / x-transformers pull in a newer torch, whose torchaudio.load needs TorchCodec and
    # breaks the renderer. Re-pin the validated torch AFTER the upstream requirements.
    $PY -m pip install -q torch==2.4.1 torchaudio==2.4.1 --index-url https://download.pytorch.org/whl/cpu
    ;;
  *) echo "✗ unknown TORCH=$TORCH (use cu121, cpu or mlx)"; exit 1 ;;
esac

# ── app deps + weights ────────────────────────────────────────────────────────────────────
$PY -m pip install -q -r requirements.txt
if [[ "$TORCH" != "mlx" ]]; then
  $PY scripts/download_weights.py
fi

echo
echo "✓ setup complete. Start the app with:  bash scripts/run.sh"
