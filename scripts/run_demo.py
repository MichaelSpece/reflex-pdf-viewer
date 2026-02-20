#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import venv
import zipfile
from pathlib import Path

BUN_VERSION = "1.3.6"
MIN_NODE_VERSION = "20.19.0"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Set up and run the Reflex PDF viewer demo.")
    parser.add_argument(
        "--setup-only",
        action="store_true",
        help="Only create the environment and install dependencies, do not start Reflex.",
    )
    return parser.parse_args()


def run(cmd: list[str], env: dict[str, str] | None = None, cwd: Path | None = None) -> None:
    subprocess.run(cmd, check=True, env=env, cwd=str(cwd) if cwd else None)


def runtime_base_dir() -> Path:
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / "reflex-pdf-viewer-demo"
    xdg_cache_home = os.environ.get("XDG_CACHE_HOME")
    if xdg_cache_home:
        return Path(xdg_cache_home) / "reflex-pdf-viewer-demo"
    return Path.home() / ".cache" / "reflex-pdf-viewer-demo"


def build_runtime_env(base: Path) -> dict[str, str]:
    reflex_dir = base / "reflex"
    web_dir = base / "web"
    states_dir = base / "states"
    (reflex_dir / "bun" / "bin").mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["REFLEX_DIR"] = str(reflex_dir)
    env["REFLEX_WEB_WORKDIR"] = str(web_dir)
    env["REFLEX_STATES_WORKDIR"] = str(states_dir)
    return env


def get_venv_python(venv_dir: Path) -> Path:
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def ensure_venv(venv_dir: Path) -> Path:
    venv_python = get_venv_python(venv_dir)

    if not venv_python.exists():
        venv.EnvBuilder(with_pip=True).create(str(venv_dir))

    try:
        run([str(venv_python), "-m", "pip", "--version"])
    except subprocess.CalledProcessError:
        run([sys.executable, "-m", "pip", "install", "virtualenv"])
        run([sys.executable, "-m", "virtualenv", str(venv_dir)])

    return venv_python


def make_executable(path: Path) -> None:
    mode = path.stat().st_mode
    path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def download_file(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url) as response, destination.open("wb") as out_file:
        shutil.copyfileobj(response, out_file)


def bun_target() -> str:
    system = platform.system()
    machine = platform.machine().lower()

    if system == "Linux":
        if machine in {"x86_64", "amd64"}:
            target = "linux-x64"
        elif machine in {"aarch64", "arm64"}:
            target = "linux-aarch64"
        else:
            raise RuntimeError(f"Unsupported platform for bun bootstrap: {system}/{machine}")
        if Path("/etc/alpine-release").exists():
            target += "-musl"
        return target

    if system == "Darwin":
        if machine in {"x86_64", "amd64"}:
            return "darwin-x64"
        if machine in {"arm64", "aarch64"}:
            return "darwin-aarch64"
        raise RuntimeError(f"Unsupported platform for bun bootstrap: {system}/{machine}")

    if system == "Windows":
        if machine in {"x86_64", "amd64"}:
            return "windows-x64"
        if machine in {"arm64", "aarch64"}:
            return "windows-aarch64"
        raise RuntimeError(f"Unsupported platform for bun bootstrap: {system}/{machine}")

    raise RuntimeError(f"Unsupported platform for bun bootstrap: {system}/{machine}")


def ensure_bun(reflex_dir: Path) -> None:
    target = bun_target()
    is_windows = target.startswith("windows-")
    bun_bin = reflex_dir / "bun" / "bin" / ("bun.exe" if is_windows else "bun")

    if bun_bin.exists():
        return

    bun_root = reflex_dir / "bun" / "bin"
    zip_name = f"bun-{target}.zip"
    zip_path = bun_root / zip_name
    bun_url = f"https://github.com/oven-sh/bun/releases/download/bun-v{BUN_VERSION}/{zip_name}"

    download_file(bun_url, zip_path)

    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(bun_root)

    extracted_dir = bun_root / f"bun-{target}"
    extracted_bin = extracted_dir / ("bun.exe" if is_windows else "bun")
    if not extracted_bin.exists():
        raise RuntimeError(f"bun binary was not found after extracting {zip_name}")

    shutil.move(str(extracted_bin), str(bun_bin))
    if not is_windows:
        make_executable(bun_bin)


def parse_semver(version: str) -> tuple[int, int, int]:
    parts = version.split(".")
    return tuple(int(x) for x in parts[:3])  # type: ignore[return-value]


def node_target() -> str:
    system = platform.system()
    machine = platform.machine().lower()

    if system == "Linux":
        if machine in {"x86_64", "amd64"}:
            return "linux-x64"
        if machine in {"aarch64", "arm64"}:
            return "linux-arm64"
    elif system == "Darwin":
        if machine in {"x86_64", "amd64"}:
            return "darwin-x64"
        if machine in {"aarch64", "arm64"}:
            return "darwin-arm64"
    elif system == "Windows":
        if machine in {"x86_64", "amd64"}:
            return "win-x64"
        if machine in {"aarch64", "arm64"}:
            return "win-arm64"

    raise RuntimeError(f"Unsupported platform for Node bootstrap: {system}/{machine}")


def node_bin_path(node_root: Path) -> Path:
    if os.name == "nt":
        return node_root / "node.exe"
    return node_root / "bin" / "node"


def has_compatible_system_node() -> bool:
    node_path = shutil.which("node")
    if not node_path:
        return False

    try:
        output = subprocess.check_output([node_path, "-v"], text=True).strip()
    except subprocess.CalledProcessError:
        return False

    current = parse_semver(output.removeprefix("v"))
    minimum = parse_semver(MIN_NODE_VERSION)
    return current >= minimum


def ensure_node(runtime_dir: Path, env: dict[str, str]) -> dict[str, str]:
    if has_compatible_system_node():
        return env

    target = node_target()
    node_dir_name = f"node-v{MIN_NODE_VERSION}-{target}"
    node_root = runtime_dir / f"node-v{MIN_NODE_VERSION}"
    node_bin = node_bin_path(node_root)

    if not node_bin.exists():
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            if target.startswith("win-"):
                archive_name = f"{node_dir_name}.zip"
                archive_path = tmp_path / archive_name
                url = f"https://nodejs.org/dist/v{MIN_NODE_VERSION}/{archive_name}"
                download_file(url, archive_path)
                with zipfile.ZipFile(archive_path) as zf:
                    zf.extractall(tmp_path)
            else:
                archive_name = f"{node_dir_name}.tar.xz"
                archive_path = tmp_path / archive_name
                url = f"https://nodejs.org/dist/v{MIN_NODE_VERSION}/{archive_name}"
                download_file(url, archive_path)
                with tarfile.open(archive_path, mode="r:xz") as tf:
                    tf.extractall(tmp_path)

            extracted_dir = tmp_path / node_dir_name
            if not extracted_dir.exists():
                raise RuntimeError(f"Failed to extract Node archive: {archive_name}")

            if node_root.exists():
                shutil.rmtree(node_root)
            shutil.move(str(extracted_dir), str(node_root))

    env = env.copy()
    env["PATH"] = f"{node_root}{os.pathsep}{env.get('PATH', '')}" if os.name == "nt" else f"{node_root / 'bin'}{os.pathsep}{env.get('PATH', '')}"
    return env


def main() -> None:
    args = parse_args()
    root_dir = Path(__file__).resolve().parent.parent
    venv_dir = root_dir / ".venv-demo"
    runtime_dir = runtime_base_dir()

    env = build_runtime_env(runtime_dir)
    ensure_bun(Path(env["REFLEX_DIR"]))
    env = ensure_node(runtime_dir, env)

    venv_python = ensure_venv(venv_dir)

    run([str(venv_python), "-m", "pip", "install", "-e", str(root_dir)], env=env)
    run(
        [str(venv_python), "-m", "pip", "install", "-r", str(root_dir / "pdf_viewer_demo" / "requirements.txt")],
        env=env,
    )

    if not args.setup_only:
        run([str(venv_python), "-m", "reflex", "run"], env=env, cwd=root_dir / "pdf_viewer_demo")


if __name__ == "__main__":
    main()
