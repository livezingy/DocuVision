#!/usr/bin/env bash
# Rebuild DocuVision Pro GPU environment (Cloud Studio / Linux).
#
# Usage:
#   python3 -m venv ~/docuvision_env
#   source ~/docuvision_env/bin/activate
#   cd backend
#   ./install_pro_gpu.sh
#
# Pro-only since v1.8 (the Lite CPU track and its separate venv were retired).
# Python 3.10/3.11 only (Pillow==10.2.0 has no cp312+ wheel).
# Install order: GPU torch -> base deps -> Paddle cu129 -> OCR packs -> cuSPARSELt re-pin.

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

python -m pip install -U pip

echo "==> PyTorch cu124 (KIE; BEFORE base deps so accelerate cannot pull CPU torch)"
python -m pip install -r requirements-gpu-torch.txt

echo "==> Base dependencies (no torch, no paddle)"
python -m pip install -r requirements.txt

echo "==> PaddlePaddle GPU cu129 (official index only for 3.3.0)"
python -m pip install paddlepaddle-gpu==3.3.0 \
  -i https://www.paddlepaddle.org.cn/packages/stable/cu129/
python -m pip install paddleocr==3.3.2
python -m pip install "paddlex[ocr]==3.3.12"

echo "==> Re-pin cuSPARSELt to torch 2.6.0+cu124 (Paddle cu129 pulls 0.7.1)"
python -m pip install -r requirements-gpu-nvidia.txt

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
echo "Pro GPU deps OK. LD_LIBRARY_PATH is set when you:"
echo "  1) source ~/docuvision_env/bin/activate  (venv activate.d hook)"
echo "  2) python run.py / pytest                 (auto in run.py & conftest)"
echo ""
echo "Start server:"
echo "  source ~/docuvision_env/bin/activate"
echo "  cd backend && DEBUG_MODE=false python run.py"
