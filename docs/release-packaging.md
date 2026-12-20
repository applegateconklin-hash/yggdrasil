# Reproducible release package

Build a Windows-ready ZIP from a committed source revision:

```powershell
python -m tools.build_release --version 046.07a --revision <commit-sha> --output <new-package.zip>
```

The builder reads tracked files from the exact Git commit, not from the working tree. It includes launchers, application and web sources, the resident-computing source, the verified library payload, Android application source, and operator documentation. It excludes `data/`, databases, disposable test worlds, run artifacts, evidence, and credentials. Existing package paths are never overwritten.

Every package contains `release.json` with the full source commit, version, and byte count and SHA-256 for every packaged source file. ZIP member order, member timestamps, permissions, and compression settings are fixed so repeated builds from the same commit and toolchain produce the same SHA-256. Keep the printed package hash with the release receipt.

The local Administrator view exposes the packaged version and full source revision under **System information**. A source checkout reports its current Git revision; an older copied release without `release.json` or Git metadata honestly reports the revision as unavailable.

The ZIP is a staged source/runtime package. It does not install itself or change a desktop shortcut. Use the qualified release-switch workflow on a disposable database copy first; live installation and shortcut cutover remain separately authorized operations.

Resident program execution is opt-in. A source package does not include the ignored `.runtime` bundle. In an isolated development or disposable test root, follow [resident-compute bootstrap instructions](resident-compute/README.md) to obtain and verify the pinned CPython-WASI/Wasmtime assets. Only then may the disposable lab be launched with `--enable-resident-computing-lab`; ordinary World Lab and permanent-world startup leave that service disabled. Do not enable it on the installed permanent-world release without its separate qualification and owner approval.
