"""Capture the pinned Wasmtime filesystem controls and local fallback availability."""
from __future__ import annotations
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
WASMTIME=ROOT/"resident_compute/.runtime/wasmtime/wasmtime-v51.0.2-x86_64-windows/wasmtime.exe"

def run(args):
    result=subprocess.run(args,capture_output=True,timeout=10)
    def decode(data):
        if data[:1] != b"\xef" and data.count(b"\x00") > len(data)//8:
            return data.decode("utf-16-le","replace").strip()
        for encoding in ("utf-8","utf-16-le","mbcs"):
            try:return data.decode(encoding).strip()
            except (UnicodeError,LookupError):continue
        return data.decode("utf-8","replace").strip()
    return {"returncode":result.returncode,"stdout":decode(result.stdout),"stderr":decode(result.stderr)}

def main(destination=ROOT/"evidence/046-05b/storage-backend-investigation.json"):
    if not WASMTIME.is_file():raise SystemExit(f"Pinned Wasmtime is missing: {WASMTIME}")
    help_run=run([str(WASMTIME),"run","--help"])
    wasi_options=run([str(WASMTIME),"-S","help"])
    toolchains={name:shutil.which(name) for name in ("rustc","cargo","cl","clang","gcc","cmake","dotnet","wsl")}
    wsl=run([toolchains["wsl"],"--status"]) if toolchains["wsl"] else None
    digest=hashlib.sha256()
    with WASMTIME.open("rb") as asset:
        for block in iter(lambda:asset.read(1024*1024),b""):digest.update(block)
    evidence={"schema":1,"runtime_sha256":digest.hexdigest(),
        "runtime_version":run([str(WASMTIME),"--version"]),
        "run_help":help_run,"wasi_options":wasi_options,"local_toolchains":toolchains,
        "wsl_status":wsl,
        "interpretation":"The CLI preopens writable host directories and limits a single I/O transfer size; it exposes no per-directory or cumulative project byte quota. Implementing a strict quota requires a quota-backed filesystem outside the CLI preopen model, or separate host policy/virtualization.",
        "references":["https://docs.wasmtime.dev/cli-options.html","https://docs.wasmtime.dev/api/wasmtime_wasi/struct.WasiCtxBuilder.html","https://bytecodealliance.github.io/zulip-archive/stream/217126-wasmtime/topic/Writing.20%26.20Using.20a.20custom.20WASI.20implementation.20with.20wasmtime.html"]}
    destination=Path(destination);destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(evidence,indent=2)+"\n",encoding="utf-8")
    print(destination)

if __name__=="__main__":
    import sys
    main(sys.argv[1] if len(sys.argv)>1 else ROOT/"evidence/046-05b/storage-backend-investigation.json")
