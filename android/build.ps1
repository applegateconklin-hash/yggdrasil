[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Sdk,
    [Parameter(Mandatory)][string]$Jdk,
    [string]$Keystore,
    [switch]$CompileOnly,
    [string]$Alias = 'watchtower',
    [string]$Output,
    [int]$VersionCode = 5,
    [string]$VersionName = '1.0.4',
    [string]$BuildToolsVersion,
    [int]$CompileSdk = 0
)
$ErrorActionPreference = 'Stop'
if (-not $CompileOnly -and (-not $Keystore -or -not $env:WATCHTOWER_SIGNING_PASSWORD)) {
    throw 'A release build needs Keystore and WATCHTOWER_SIGNING_PASSWORD. Use CompileOnly for unsigned verification.'
}
if ($VersionCode -lt 1 -or $VersionName -notmatch '^\d+\.\d+\.\d+(?:-[a-z0-9.]+)?$') {
    throw 'Supply a positive version code and a semantic version name.'
}
if (-not $Output) {
    $suffix = if ($CompileOnly) { '-UNSIGNED-COMPILE-CHECK' } else { '' }
    $Output = Join-Path $PSScriptRoot "out/Yggdrasil-Watchtower-$VersionName$suffix.apk"
}
$Output = [IO.Path]::GetFullPath($Output)
if (-not $CompileOnly) { $Keystore = (Resolve-Path -LiteralPath $Keystore).Path }
$Sdk = (Resolve-Path -LiteralPath $Sdk).Path
$Jdk = (Resolve-Path -LiteralPath $Jdk).Path
if (-not $BuildToolsVersion) {
    $BuildToolsVersion = (Get-ChildItem -LiteralPath (Join-Path $Sdk 'build-tools') -Directory |
        Sort-Object { [version]($_.Name -replace '-.*$','') } -Descending |
        Select-Object -First 1 -ExpandProperty Name)
}
if ($CompileSdk -le 0) {
    $CompileSdk = (Get-ChildItem -LiteralPath (Join-Path $Sdk 'platforms') -Directory |
        Where-Object Name -Match '^android-\d+(?:\.\d+)?$' |
        Sort-Object {
            $platformVersion = $_.Name.Substring(8)
            if ($platformVersion -notmatch '\.') { $platformVersion += '.0' }
            [version]$platformVersion
        } -Descending |
        Select-Object -First 1 -ExpandProperty Name).Substring(8)
    $CompileSdk = [int][math]::Floor([double]$CompileSdk)
}
$tools = Join-Path $Sdk ('build-tools/' + $BuildToolsVersion)
$androidJar = Join-Path $Sdk ('platforms/android-' + $CompileSdk + '/android.jar')
$env:JAVA_HOME = $Jdk
$javac = Join-Path $Jdk 'bin/javac.exe'
$jar = Join-Path $Jdk 'bin/jar.exe'
$aapt = Join-Path $tools 'aapt2.exe'
$dexer = Join-Path $tools 'd8.bat'
$aligner = Join-Path $tools 'zipalign.exe'
$signer = Join-Path $tools 'apksigner.bat'

function Invoke-BuildStep([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$(Split-Path $Program -Leaf) exited with code $LASTEXITCODE." }
}

foreach ($path in @($javac, $jar, $aapt, $dexer, $aligner, $signer, $androidJar)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing build input $path" }
}

$parent = Split-Path $Output -Parent
New-Item -ItemType Directory -Path $parent -Force | Out-Null
if (Test-Path -LiteralPath $Output) { throw 'APK already exists. Build to a new destination.' }
$stage = Join-Path $parent ('build-' + [guid]::NewGuid().ToString('N'))
$classes = Join-Path $stage 'classes'
$dex = Join-Path $stage 'dex'
$source = Join-Path $stage 'generated'
New-Item -ItemType Directory -Path $classes,$dex,$source | Out-Null
$compiled = Join-Path $stage 'resources.zip'
$unsigned = Join-Path $stage 'unsigned.apk'
$aligned = Join-Path $stage 'aligned.apk'
$classJar = Join-Path $stage 'watchtower.jar'
$manifest = Join-Path $stage 'AndroidManifest.xml'
[xml]$manifestDocument = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'AndroidManifest.xml'))
$androidNamespace = 'http://schemas.android.com/apk/res/android'
[void]$manifestDocument.DocumentElement.SetAttribute('versionCode', $androidNamespace, [string]$VersionCode)
[void]$manifestDocument.DocumentElement.SetAttribute('versionName', $androidNamespace, $VersionName)
$manifestDocument.Save($manifest)

Invoke-BuildStep $aapt @('compile','--dir',(Join-Path $PSScriptRoot 'res'),'-o',$compiled)
Invoke-BuildStep $aapt @('link','--manifest',$manifest,'-I',$androidJar,'--java',$source,
    '-A',(Join-Path $PSScriptRoot 'assets'),'-o',$unsigned,$compiled)
$sourceFiles = @(Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'src'),$source -Filter '*.java' -Recurse -File).FullName
Invoke-BuildStep $javac (@('--release','8','-encoding','UTF-8','-classpath',$androidJar,'-d',$classes) + $sourceFiles)
Invoke-BuildStep $jar @('--create','--file',$classJar,'-C',$classes,'.')
Invoke-BuildStep $dexer @('--release','--lib',$androidJar,'--min-api','26','--output',$dex,$classJar)
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::Open($unsigned, [IO.Compression.ZipArchiveMode]::Update)
try {
    [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, (Join-Path $dex 'classes.dex'), 'classes.dex') | Out-Null
} finally {
    $zip.Dispose()
}
Invoke-BuildStep $aligner @('-f','4',$unsigned,$aligned)
if ($CompileOnly) {
    Copy-Item -LiteralPath $aligned -Destination $Output
    Write-Output 'UNSIGNED COMPILE CHECK ONLY. Not an installable release or upgrade.'
} else {
    Invoke-BuildStep $signer @('sign','--ks',$Keystore,'--ks-key-alias',$Alias,'--ks-pass',
        'env:WATCHTOWER_SIGNING_PASSWORD','--key-pass','env:WATCHTOWER_SIGNING_PASSWORD','--out',$Output,$aligned)
    Invoke-BuildStep $signer @('verify','--verbose','--print-certs',$Output)
}
Invoke-BuildStep $aligner @('-c','4',$Output)
$checksum = (Get-FileHash -Algorithm SHA256 -LiteralPath $Output).Hash.ToLowerInvariant()
[IO.File]::WriteAllText($Output + '.sha256', ($checksum + '  ' + (Split-Path $Output -Leaf) + [char]10),
    [Text.UTF8Encoding]::new($false))
Write-Output $Output
Write-Output $checksum
