"""Build the project-local hard-quota CPython-WASI host and Python cache."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOL_ROOT = ROOT / "resident_compute" / ".toolchain"
RUSTUP_HOME = TOOL_ROOT / "rustup"
CARGO_HOME = TOOL_ROOT / "cargo"
TARGET = ROOT / "tools" / "resident_compute" / "quota_wasi_host" / "target"
RUST_VERSION = "1.100.1"
TRIPLE = "x86_64-pc-windows-msvc"
RUSTUP_INIT_URL = "https://static.rust-lang.org/rustup/dist/x86_64-pc-windows-msvc/rustup-init.exe"
RUSTUP_INIT_SHA256 = "0dc87b5146cae6cc2f7dd73ba0c44d5937cdbb50b3937d6a5bb3b9a8f303876b"


def _run(command: list[str], env: dict[str, str]) -> None:
    subprocess.run(command, cwd=ROOT, env=env, check=True)


def build() -> Path:
    if os.name != "nt" or os.environ.get("PROCESSOR_ARCHITECTURE", "").lower() not in {"amd64", "x86_64"}:
        raise RuntimeError("The quota WASI host build currently supports Windows x64 only")

    env = os.environ.copy()
    env.update({"RUSTUP_HOME": str(RUSTUP_HOME), "CARGO_HOME": str(CARGO_HOME),
                "CARGO_TARGET_DIR": str(TARGET), "CARGO_BUILD_JOBS": "2",
                "RUSTC_BOOTSTRAP": "1"})
    rustup = CARGO_HOME / "bin" / "rustup.exe"
    cargo = CARGO_HOME / "bin" / "cargo.exe"
    if not rustup.is_file():
        rustup.parent.mkdir(parents=True, exist_ok=True)
        bootstrap = TOOL_ROOT / "bootstrap" / "rustup-init.exe"
        bootstrap.parent.mkdir(parents=True, exist_ok=True)
        if not bootstrap.is_file() or hashlib.sha256(bootstrap.read_bytes()).hexdigest() != RUSTUP_INIT_SHA256:
            partial = bootstrap.with_suffix(".partial")
            try:
                with urllib.request.urlopen(RUSTUP_INIT_URL, timeout=60) as response, partial.open("wb") as out:
                    shutil.copyfileobj(response, out)
                if hashlib.sha256(partial.read_bytes()).hexdigest() != RUSTUP_INIT_SHA256:
                    raise RuntimeError("Official rustup-init SHA-256 mismatch")
                partial.replace(bootstrap)
            finally:
                partial.unlink(missing_ok=True)
        _run([str(bootstrap), "-y", "--no-modify-path", "--profile", "minimal",
              "--default-host", TRIPLE, "--default-toolchain", RUST_VERSION], env)
    if not cargo.is_file():
        raise RuntimeError("Project-local Cargo installation did not complete")

    versioned = f"{RUST_VERSION}-{TRIPLE}"
    toolchains = RUSTUP_HOME / "toolchains"
    exact = toolchains / versioned
    stable = toolchains / f"stable-{TRIPLE}"
    if exact.is_dir():
        selected = versioned
    elif stable.is_dir():
        env.pop("RUSTUP_TOOLCHAIN", None)
        version_output = subprocess.check_output(
            [str(rustup), "run", f"stable-{TRIPLE}", "rustc", "--version"], env=env, text=True)
        if version_output.startswith(f"rustc {RUST_VERSION} "):
            selected = f"stable-{TRIPLE}"
        else:
            _run([str(rustup), "toolchain", "install", versioned, "--profile", "minimal"], env)
            selected = versioned
    else:
        env.pop("RUSTUP_TOOLCHAIN", None)
        _run([str(rustup), "toolchain", "install", versioned, "--profile", "minimal"], env)
        selected = versioned
    env["RUSTUP_TOOLCHAIN"] = selected
    lld = toolchains / selected / "lib" / "rustlib" / TRIPLE / "bin" / "rust-lld.exe"
    if not lld.is_file():
        raise RuntimeError("Pinned Rust toolchain lacks rust-lld")
    env["RUSTFLAGS"] = f"-Z unstable-options -C linker-flavor=msvc-lld -C linker={lld}"
    _run([str(cargo), "build", "--locked", "--release", "--manifest-path",
          str(ROOT / "tools" / "resident_compute" / "quota_wasi_host" / "Cargo.toml")], env)

    assets = ROOT / "resident_compute" / ".runtime" / "python-wasi"
    host = TARGET / "release" / "ygg-quota-wasi-host.exe"
    if not (assets / "python.wasm").is_file():
        raise RuntimeError("Run bootstrap_runtime.py before building the quota host")
    installed = assets / "ygg-quota-wasi-host.exe"
    shutil.copy2(host, installed)
    compiled = assets / "python.cwasm"
    _run([str(installed), "--precompile", str(assets / "python.wasm"), str(compiled)], env)
    print("Quota-enforcing CPython-WASI host ready at", installed)
    return installed


if __name__ == "__main__":
    build()
