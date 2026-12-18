param([Parameter(Mandatory=$true)][string]$ProjectRoot)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath($ProjectRoot)
$launcher = Join-Path $root 'Launch-Test-Lab.cmd'
$icon = Join-Path $root 'web\yggdrasil.ico'
if (-not (Test-Path -LiteralPath $launcher -PathType Leaf)) { throw "Launcher missing: $launcher" }
if (-not (Test-Path -LiteralPath $icon -PathType Leaf)) { throw "Icon missing: $icon" }
$desktop = [Environment]::GetFolderPath([Environment+SpecialFolder]::DesktopDirectory)
if ([string]::IsNullOrWhiteSpace($desktop)) { throw 'Windows did not resolve the Desktop known folder.' }
$shortcutPath = Join-Path $desktop 'YGGDRASIL Test Lab.lnk'
$shell = New-Object -ComObject WScript.Shell
if (Test-Path -LiteralPath $shortcutPath) {
  $existing = $shell.CreateShortcut($shortcutPath)
  if ([IO.Path]::GetFullPath($existing.TargetPath) -ne [IO.Path]::GetFullPath($launcher)) {
    throw "A different file already uses the requested shortcut name: $shortcutPath"
  }
}
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $launcher
$shortcut.WorkingDirectory = $root
$shortcut.IconLocation = "$icon,0"
$shortcut.Description = 'Launch the isolated WATCHTOWER Test Lab without the resident world interface.'
$shortcut.Save()
Write-Output "Installed: $shortcutPath"
