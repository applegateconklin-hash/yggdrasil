
# YGG-046-07A production command runbook

**Execution gate: Matthew explicitly authorizes the installation window.** Use the authenticated installed application's Administrator view to verify Vesper's identity, paused state, inactive visitor and drained work. Record an owner-private status receipt. Stop via the existing Administrator controls, verify the listener is gone and exclude other launchers. Preserve all other worlds and sidecars. Keep Vesper paused throughout.

Fill the following PowerShell variables from the actual installed shortcut and registry. Validate the path set together before running commands. The original selected database is distinct from the candidate and is never replaced. Use a new, access-controlled session folder outside all release trees. The copy operation assumes ordinary, local files and a quiescent data tree. If the installation contains redirected paths, a nonstandard data root or externally stored assets, inventory and include those separately before proceeding.

```powershell
$ActiveLink = '<absolute existing .lnk>'
$OldData = '<absolute complete installed data directory>'
$OldSelected = '<absolute selected schema-17 database>'
$Zip = '<absolute verified ZIP>'
$Session = '<absolute new private backup/staging directory>'
$Expected = 'e634e696e84eeb7e3e5190485e6eb13eb9b692ba26a2f4244722df9a152c9288'
$Candidate = Join-Path $Session 'YGGDRASIL-046.07a-6114e50261c0'
$Control = Join-Path $Session 'switch'
$Snapshot = Join-Path $Session 'schema17'
$Upgrade = Join-Path $Session 'schema18'
$BackupData = Join-Path $Session 'original-data'
if (Test-Path -LiteralPath $Session) { throw 'Use a fresh private directory' }
if ((Get-FileHash -LiteralPath $Zip -Algorithm SHA256).Hash -ne $Expected) { throw 'Package hash mismatch' }
New-Item -ItemType Directory -Path $Session -ErrorAction Stop | Out-Null
Copy-Item -LiteralPath $ActiveLink -Destination (Join-Path $Session 'original.lnk') -ErrorAction Stop
Expand-Archive -LiteralPath $Zip -DestinationPath $Session -ErrorAction Stop
Push-Location $Candidate
$manifest = Get-Content -Raw -LiteralPath (Join-Path $Candidate 'release.json') | ConvertFrom-Json
if ($manifest.source_commit -ne '6114e50261c0c3e30919eb345a09d9f54738ab8a') { throw 'Unexpected source' }
foreach ($entry in $manifest.files.PSObject.Properties) {
    $item = Get-Item -LiteralPath (Join-Path $Candidate $entry.Name) -ErrorAction Stop
    if ($item.Length -ne $entry.Value.bytes -or (Get-FileHash -LiteralPath $item.FullName).Hash -ne $entry.Value.sha256) {
        throw "Package member failed verification: $($entry.Name)"
    }
}
robocopy $OldData $BackupData /E /COPY:DAT /DCOPY:DAT /XJ /R:0 /W:0
if ($LASTEXITCODE -ge 8) { throw 'Data-tree backup failed' }
py -3.12 -m tools.preserve baseline $OldSelected $Snapshot --resident Vesper
if ($LASTEXITCODE) { throw 'Baseline verification failed' }
py -3.12 -m tools.preserve upgrade (Join-Path $Snapshot 'world.sqlite3') $Upgrade --resident Vesper
if ($LASTEXITCODE) { throw 'Upgrade preservation failed' }
```

Compare the quiescent source data tree, the backup and any external assets with a private per-file size and SHA-256 manifest. Keep all originals and the schema-17 snapshot. Copy the verified data tree to the clean candidate's data directory with the same relative layout. Map the selected path under that tree, verify the copied registry resolves it with the same lineage, and put the upgraded file at that staged selected path only. Stop if the staged selected DB has WAL or SHM sidecars or if the durable registry does not pick the intended file. Keep the archived schema-18 copy and digest. Verify staged nonselected worlds and assets against the backup. Avoid copying ignored runtime bundles or production locks into the new release. If these files are present, inventory them and preserve them privately with the backup, then handle them explicitly in staging.

Use an absolute private desktop configuration for the new versioned release. Preserve existing port, Ollama policy, WATCHTOWER scope and verified base-world identity. Set its world path to the **candidate base** so the copied registry can resolve the selected candidate world. Omit the lab execution switch. Create a proposed shortcut separate from the active shortcut. Its target must be the same approved `pythonw.exe` interpreter and its working directory the versioned candidate root.

For the standard layout, run the following after the source/backup tree comparison. The relative path must be the selected DB path under the original data root, whether it is the base DB or a registered world.

```powershell
$StagedData = Join-Path $Candidate 'data'
$RelativeSelected = '<selected database path relative to original data root>'
if (Test-Path -LiteralPath $StagedData) { throw 'Expected a clean extracted package' }
robocopy $BackupData $StagedData /E /COPY:DAT /DCOPY:DAT /XJ /R:0 /W:0
if ($LASTEXITCODE -ge 8) { throw 'Candidate data staging failed' }
$StagedDb = [IO.Path]::GetFullPath((Join-Path $StagedData $RelativeSelected))
$StagedPrefix = [IO.Path]::GetFullPath($StagedData) + [IO.Path]::DirectorySeparatorChar
if (!$StagedDb.StartsWith($StagedPrefix, [StringComparison]::OrdinalIgnoreCase) -or !(Test-Path -LiteralPath $StagedDb -PathType Leaf)) { throw 'Selected database path is outside the staged tree or missing' }
if ((Test-Path -LiteralPath "$StagedDb-wal") -or (Test-Path -LiteralPath "$StagedDb-shm")) { throw 'Staged DB has sidecars and requires manual reconciliation' }
$UpgradedDb = Join-Path $Upgrade 'world.sqlite3'
Copy-Item -LiteralPath $UpgradedDb -Destination $StagedDb -ErrorAction Stop
if ((Get-FileHash -LiteralPath $StagedDb).Hash -ne (Get-FileHash -LiteralPath $UpgradedDb).Hash) { throw 'Candidate DB transfer failed verification' }
```

```powershell
$Proposed = Join-Path $Session 'proposed.lnk'
$CandidateConfig = '<absolute verified candidate desktop.json>'
$Pythonw = '<absolute existing Python 3.12 pythonw.exe>'
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($Proposed)
$link.TargetPath = $Pythonw
$link.WorkingDirectory = $Candidate
$link.Arguments = '"{0}" --config "{1}"' -f (Join-Path $Candidate 'Launch-Yggdrasil.pyw'), $CandidateConfig
$link.Save()
py -3.12 -m tools.release_switch prepare $Control $ActiveLink $Proposed
if ($LASTEXITCODE) { throw 'Launcher pairing or preservation failed' }
py -3.12 -m tools.release_switch status $Control
if ($LASTEXITCODE) { throw 'Could not verify launcher state' }
# Review the previous active side and null pending transaction before continuing.
py -3.12 -m tools.release_switch activate $Control
if ($LASTEXITCODE) { throw 'Activation refused. Inspect status before any recovery' }
py -3.12 -m tools.release_switch status $Control
# After candidate active / no pending is confirmed:
Start-Process -FilePath $ActiveLink
```

Verify readiness, source, schema 18, same identity and lineage, paused resident, inactive visitor, disabled computing, and preservation of prior rows. Check ancillary files and other registrations against the private comparison. Leave the resident paused. For an interrupted launcher transaction, inspect status then use `py -3.12 -m tools.release_switch recover $Control` with both runtimes offline. Recovery and rollback preserve both sides when checks fail.

For rollback, capture a new verified private baseline of the candidate database after authenticated shutdown. Independently retain candidate data and sidecars. Unless newer changes are present, the transactional tool verifies the retained previous pair against the pre-switch receipt and selects it without rewriting the original world. If the tool reports newer world changes or changed previous records, stop and reconcile privately with Matthew.

```powershell
$CandidateSelected = '<absolute verified candidate selected database>'
py -3.12 -m tools.preserve baseline $CandidateSelected (Join-Path $Session 'rollback-candidate-seal') --resident Vesper
if ($LASTEXITCODE) { throw 'Could not seal candidate changes' }
py -3.12 -m tools.release_switch rollback $Control
if ($LASTEXITCODE) { throw 'Rollback refused. Keep both releases for review' }
py -3.12 -m tools.release_switch status $Control
# After previous active / no pending is confirmed:
Start-Process -FilePath $ActiveLink
```

Confirm authenticated schema-17 readiness, the original world and identity, and paused status. Retain both runtime/data pairs and receipts until Matthew closes the recovery window.
