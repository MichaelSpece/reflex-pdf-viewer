#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="${ROOT_DIR}/.venv-demo"

if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
else
  PYTHON_BIN="python"
fi

if [ ! -d "${VENV_DIR}" ]; then
  "${PYTHON_BIN}" -m venv "${VENV_DIR}"
fi

VENV_PYTHON="${VENV_DIR}/bin/python"

if [ ! -x "${VENV_PYTHON}" ] || ! "${VENV_PYTHON}" -m pip --version >/dev/null 2>&1; then
  "${PYTHON_BIN}" -m virtualenv "${VENV_DIR}"
fi

"${VENV_PYTHON}" -m pip install -e "${ROOT_DIR}"
"${VENV_PYTHON}" -m pip install -r "${ROOT_DIR}/pdf_viewer_demo/requirements.txt"

cd "${ROOT_DIR}/pdf_viewer_demo"
"${VENV_PYTHON}" -m reflex run
