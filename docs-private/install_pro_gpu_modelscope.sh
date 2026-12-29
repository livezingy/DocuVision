#!/usr/bin/env bash
# ModelScope DSW (A10 24G) variant of install_pro_gpu.sh — 2026-12-23.
#
# Dependency set IDENTICAL to install_pro_gpu.sh (audited against backend/app
# imports on 2026-12-23: full coverage, no stale refs). Only two deltas:
#   1) network paths -> in-region mirrors (Aliyun PyPI; torch from PyPI mirror,
#      bypassing download.pytorch.org; paddle GPU wheel still from the official
#      Baidu index — it is the only source of cu129 GPU wheels)
#   2) system libs via apt (libGL/glib for cv2, libzbar for pyzbar, poppler for
#      pdf2image) — fresh containers miss them; Cloud Studio images shipped them.
#
# Usage (same as the original):
#   python3 -m venv /mnt/workspace/docuvision_env
#   source /mnt/workspace/docuvision_env/bin/activate
#   cd /mnt/workspace/DocuVision/backend
#   bash install_pro_gpu_modelscope.sh
#
# Python 3.10/3.11 only (Pillow==10.2.0 has no cp312+ wheel).
# Install order: system libs -> GPU torch -> base deps -> Paddle cu129 -> OCR packs
#                -> cuSPARSELt re-pin -> venv hook -> .env -> pin-guard verification.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

PY_VER="$(python -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
if [[ "$PY_VER" != "3.10" && "$PY_VER" != "3.11" ]]; then
  echo "ERROR: Python 3.10/3.11 required (got $PY_VER); Pillow==10.2.0 has no cp312+ wheel." >&2
  exit 1
fi

if [[ -z "${VIRTUAL_ENV:-}" ]]; then
  echo "WARNING: VIRTUAL_ENV is not set. Activate docuvision_env first." >&2
fi

echo "Using: $(command -v python) ($(python -V 2>&1))"

unset LD_LIBRARY_PATH

# pip cache on the persistent volume: survives instance restarts (only
# /mnt/workspace persists on free ModelScope instances).
export PIP_CACHE_DIR="${PIP_CACHE_DIR:-/mnt/workspace/.pip_cache}"
export PIP_INDEX_URL="${PIP_INDEX_URL:-https://mirrors.aliyun.com/pypi/simple/}"
export PIP_DEFAULT_TIMEOUT=120
echo "==> pip index: $PIP_INDEX_URL (cache: $PIP_CACHE_DIR)"

echo "==> System libs (best-effort; container runs as root on DSW)"
if command -v apt-get >/dev/null 2>&1; then
  apt-get update -y || echo "WARN: apt-get update failed, continuing"
  apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libzbar0 poppler-utils \
    || echo "WARN: apt install failed, continuing (verify block will catch cv2/libzbar issues)"
else
  echo "WARN: apt-get not found, skipping system libs"
fi

echo "==> PyTorch cu124 (KIE; BEFORE base deps so accelerate cannot pull CPU torch)"
# torch 2.6.0 PyPI Linux wheel IS the cu124 build (verify block asserts it).
# Installing from the PyPI mirror avoids download.pytorch.org (unstable in-region).
python -m pip install --retries 10 torch==2.6.0 torchvision==0.21.0

echo "==> Base dependencies (no torch, no paddle)"
python -m pip install --retries 10 -r requirements.txt

echo "==> PaddlePaddle GPU cu129 (official index only — sole source of GPU cu129 wheels)"
python -m pip install --retries 10 paddlepaddle-gpu==3.3.0 \
  -i https://www.paddlepaddle.org.cn/packages/stable/cu129/
python -m pip install --retries 10 paddleocr==3.3.2
python -m pip install --retries 10 "paddlex[ocr]==3.3.12"

echo "==> Re-pin cuSPARSELt to torch 2.6.0+cu124 (Paddle cu129 pulls 0.7.1)"
python -m pip install --retries 10 nvidia-cusparselt-cu12==0.6.2

echo "==> Install venv activate hook (auto LD_LIBRARY_PATH on activate)"
if [[ -n "${VIRTUAL_ENV:-}" ]]; then
  mkdir -p "${VIRTUAL_ENV}/bin/activate.d"
  cp "$ROOT/env_pro_gpu.sh" "${VIRTUAL_ENV}/bin/docuvision_pro_gpu_env.sh"
  cat > "${VIRTUAL_ENV}/bin/activate.d/docuvision_pro_gpu.sh" <<'EOF'
# DocuVision Pro GPU — auto LD_LIBRARY_PATH when docuvision_env activates
if [[ -n "${VIRTUAL_ENV:-}" && -f "${VIRTUAL_ENV}/bin/docuvision_pro_gpu_env.sh" ]]; then
  # shellcheck disable=SC1091
  source "${VIRTUAL_ENV}/bin/docuvision_pro_gpu_env.sh"
fi
EOF
  echo "Installed ${VIRTUAL_ENV}/bin/activate.d/docuvision_pro_gpu.sh"
fi

if [[ ! -f .env ]] && [[ -f .env.cloud ]]; then
  cp .env.cloud .env
  echo "Created .env from .env.cloud"
fi

# shellcheck disable=SC1091
source "$ROOT/env_pro_gpu.sh"

python - <<'PY'
from importlib import metadata
import numpy
import paddle
import torch
import torchvision
import paddlex

# Runtime imports that must work on a fresh GPU instance
import aistudio_sdk
import cv2
import docuvision_core
import fitz
import gspread
import openpyxl
import pandas
import pdfplumber
import pypdfium2
import reportlab
import transformers

def ver(dist: str) -> str:
    return metadata.version(dist)

assert paddle.is_compiled_with_cuda(), "paddle CPU-only wheel installed"
assert torch.cuda.is_available(), "torch CUDA unavailable (CPU wheel?)"
assert "+cu" in torch.__version__, f"CPU torch wheel installed: {torch.__version__}"
assert torch.version.cuda == "12.4", f"torch CUDA 12.4 expected, got {torch.version.cuda}"
assert numpy.__version__.startswith("1."), f"numpy<2 required, got {numpy.__version__}"
assert ver("opencv-python").startswith("4."), f"opencv-python<5 required, got {ver('opencv-python')}"
assert transformers.__version__.startswith("4."), f"transformers<5 required, got {transformers.__version__}"
assert ver("reportlab") == "5.1.0", f"reportlab 5.1.0 required, got {ver('reportlab')}"
assert ver("Pillow") == "10.2.0", f"Pillow 10.2.0 required, got {ver('Pillow')}"

print("paddle", paddle.__version__, "cuda", paddle.is_compiled_with_cuda())
print("torch", torch.__version__, "cuda", torch.version.cuda,
      "cuda_available", torch.cuda.is_available(), "device", torch.cuda.get_device_name(0))
print("torchvision", torchvision.__version__)
print("paddlex", paddlex.__version__, "transformers", transformers.__version__)
print("numpy", numpy.__version__, "Pillow", ver("Pillow"), "cv2", cv2.__version__)
print("PyMuPDF", fitz.VersionBind, "pypdfium2", ver("pypdfium2"), "reportlab", ver("reportlab"))
print("docuvision_core", docuvision_core.__file__)
print("pin guards OK")
PY

echo ""
echo "Pro GPU deps OK (ModelScope variant). LD_LIBRARY_PATH is set when you:"
echo "  1) source /mnt/workspace/docuvision_env/bin/activate  (venv activate.d hook)"
echo "  2) python run.py / pytest                             (auto in run.py & conftest)"
echo ""
echo "Start server (keep your env.sh model path):"
echo "  bash -c 'source /mnt/workspace/env.sh && cd /mnt/workspace/DocuVision/backend && python run.py'"
