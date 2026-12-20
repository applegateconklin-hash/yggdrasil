# Reproducible release package

Build a Windows-ready ZIP from a committed source revision:

```powershell
python -m tools.build_release --version 046.07a --revision <commit-sha> --output <new-package.zip>
```

The builder reads tracked files from the exact Git commit, not from the working tree. It includes launchers, application and web sources, the resident-computing source, the verified library payload, Android application source, and operator documentation. It excludes `data/`, databases, disposable test worlds, run artifacts, evidence, and credentials. Existing package paths are never overwritten.

Every package contains `release.json` with the full source commit, version, and byte count and SHA-256 for every packaged source file. ZIP member order, member timestamps, permissions, and compression settings are fixed so repeated builds from the same commit and toolchain produce the same SHA-256. Keep the printed package hash with the release receipt.

The local Administrator view exposes the packaged version and full source revision under **System information**. A source checkout reports its current Git revision; an older copied release without `release.json` or Git metadata honestly reports the revision as unavailable.

The ZIP is a staged source/runtime package. It does not install itself or change a desktop shortcut. Use the qualified release-switch workflow on a disposable database copy first; live installation and shortcut cutover remain separately authorized operations.
