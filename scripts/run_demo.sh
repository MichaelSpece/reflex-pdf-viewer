#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="${ROOT_DIR}/.venv-demo"
RUNTIME_BASE_DIR="${XDG_CACHE_HOME:-${HOME}/.cache}/reflex-pdf-viewer-demo"
REFLEX_RUNTIME_DIR="${RUNTIME_BASE_DIR}/reflex"
REFLEX_WEB_DIR="${RUNTIME_BASE_DIR}/web"
REFLEX_STATES_DIR="${RUNTIME_BASE_DIR}/states"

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

# Keep Reflex runtime artifacts in Linux-native cache paths (avoids NTFS cleanup races on /mnt/c).
export REFLEX_DIR="${REFLEX_RUNTIME_DIR}"
export REFLEX_WEB_WORKDIR="${REFLEX_WEB_DIR}"
export REFLEX_STATES_WORKDIR="${REFLEX_STATES_DIR}"
mkdir -p "${REFLEX_DIR}/bun/bin"

ensure_bun() {
  local bun_version="1.3.6"
  local bun_root="${REFLEX_DIR}/bun"
  local bun_bin="${bun_root}/bin/bun"

  if [ -x "${bun_bin}" ]; then
    return
  fi

  if ! command -v unzip >/dev/null 2>&1; then
    echo "unzip is required to install bun." >&2
    exit 1
  fi

  local os arch target zip_file bun_url
  os="$(uname -s)"
  arch="$(uname -m)"

  case "${os}:${arch}" in
    Linux:x86_64) target="linux-x64" ;;
    Linux:aarch64 | Linux:arm64) target="linux-aarch64" ;;
    Darwin:x86_64) target="darwin-x64" ;;
    Darwin:arm64) target="darwin-aarch64" ;;
    *)
      echo "Unsupported platform for bun bootstrap: ${os}/${arch}" >&2
      exit 1
      ;;
  esac

  if [[ "${target}" == linux-* ]] && [ -f /etc/alpine-release ]; then
    target="${target}-musl"
  fi

  zip_file="${bun_root}/bin/bun-${target}.zip"
  bun_url="https://github.com/oven-sh/bun/releases/download/bun-v${bun_version}/bun-${target}.zip"

  mkdir -p "${bun_root}/bin"
  curl -fsSL "${bun_url}" > "${zip_file}"
  unzip -oqd "${bun_root}/bin" "${zip_file}"
  mv "${bun_root}/bin/bun-${target}/bun" "${bun_bin}"
  chmod +x "${bun_bin}"
}

version_ge() {
  # Returns success when $1 >= $2.
  [ "$(printf '%s\n' "$2" "$1" | sort -V | head -n1)" = "$2" ]
}

ensure_node() {
  local node_version="20.19.0"
  local node_root="${RUNTIME_BASE_DIR}/node-v${node_version}"
  local node_bin="${node_root}/bin/node"

  if command -v node >/dev/null 2>&1; then
    local current_version
    current_version="$(node -v 2>/dev/null | sed 's/^v//')"
    if version_ge "${current_version}" "${node_version}"; then
      return
    fi
  fi

  if [ ! -x "${node_bin}" ]; then
    local os arch target archive url extracted_dir
    os="$(uname -s)"
    arch="$(uname -m)"

    case "${os}:${arch}" in
      Linux:x86_64) target="linux-x64" ;;
      Linux:aarch64 | Linux:arm64) target="linux-arm64" ;;
      Darwin:x86_64) target="darwin-x64" ;;
      Darwin:arm64) target="darwin-arm64" ;;
      *)
        echo "Unsupported platform for Node bootstrap: ${os}/${arch}" >&2
        exit 1
        ;;
    esac

    archive="${RUNTIME_BASE_DIR}/node-v${node_version}-${target}.tar.xz"
    url="https://nodejs.org/dist/v${node_version}/node-v${node_version}-${target}.tar.xz"
    extracted_dir="${RUNTIME_BASE_DIR}/node-v${node_version}-${target}"

    mkdir -p "${RUNTIME_BASE_DIR}"
    curl -fsSL "${url}" > "${archive}"
    tar -xJf "${archive}" -C "${RUNTIME_BASE_DIR}"
    rm -f "${archive}"
    rm -rf "${node_root}"
    mv "${extracted_dir}" "${node_root}"
  fi

  export PATH="${node_root}/bin:${PATH}"
}

ensure_bun
ensure_node

"${VENV_PYTHON}" -m pip install -e "${ROOT_DIR}"
"${VENV_PYTHON}" -m pip install -r "${ROOT_DIR}/pdf_viewer_demo/requirements.txt"

cd "${ROOT_DIR}/pdf_viewer_demo"
"${VENV_PYTHON}" -m reflex run
