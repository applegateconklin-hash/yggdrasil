param([Parameter(Mandatory = $true)][string]$Root)

$ErrorActionPreference = 'Stop'
$rootPath = [System.IO.Path]::GetFullPath($Root)
$image = Join-Path $rootPath 'bounded-volume.vhdx'
$mount = Join-Path $rootPath 'mount'
$ready = Join-Path $rootPath 'ready.json'
$release = Join-Path $rootPath 'release'
$done = Join-Path $rootPath 'done.json'
$script = Join-Path $rootPath 'create-vdisk.txt'
if ((Test-Path -LiteralPath $image) -or (Test-Path -LiteralPath $ready)) {
    throw 'The disposable image or receipt already exists.'
}
New-Item -ItemType Directory -Path $mount -ErrorAction Stop | Out-Null
$attached = $false
try {
    @(
        "create vdisk file=`"$image`" maximum=64 type=expandable",
        "select vdisk file=`"$image`"",
        'attach vdisk'
    ) | Set-Content -LiteralPath $script -Encoding Ascii
    $diskpartOutput = & diskpart.exe /s $script 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) { throw "DiskPart failed: $diskpartOutput" }
    $diskImage = Get-DiskImage -ImagePath $image -ErrorAction Stop
    if (-not $diskImage.Attached) { throw "VHDX did not attach: $diskpartOutput" }
    $attached = $true
    $disk = $diskImage | Get-Disk
    if ($disk.Size -gt 70MB -or $disk.Size -lt 60MB) {
        throw "Unexpected virtual disk size: $($disk.Size)"
    }
    Initialize-Disk -Number $disk.Number -PartitionStyle GPT -ErrorAction Stop | Out-Null
    $partition = New-Partition -DiskNumber $disk.Number -UseMaximumSize -ErrorAction Stop
    $partition | Format-Volume -FileSystem NTFS -NewFileSystemLabel 'YGG046C-Disposable' -Confirm:$false -Force -ErrorAction Stop | Out-Null
    Add-PartitionAccessPath -DiskNumber $disk.Number -PartitionNumber $partition.PartitionNumber -AccessPath $mount -ErrorAction Stop
    $volume = Get-Volume -FilePath $mount -ErrorAction Stop
    @{ status = 'ready'; image = $image; mount = $mount; disk_number = $disk.Number;
       volume_size_bytes = $volume.Size; volume_free_bytes = $volume.SizeRemaining } |
        ConvertTo-Json | Set-Content -LiteralPath $ready -Encoding UTF8
    $until = (Get-Date).AddMinutes(12)
    while ((-not (Test-Path -LiteralPath $release)) -and (Get-Date) -lt $until) {
        Start-Sleep -Milliseconds 500
    }
} catch {
    @{ status = 'error'; message = $_.Exception.Message } |
        ConvertTo-Json | Set-Content -LiteralPath $ready -Encoding UTF8
} finally {
    if ($attached) {
        try {
            Dismount-DiskImage -ImagePath $image -ErrorAction Stop | Out-Null
            @{ status = 'detached' } | ConvertTo-Json | Set-Content -LiteralPath $done -Encoding UTF8
        } catch {
            @{ status = 'detach_error'; message = $_.Exception.Message } |
                ConvertTo-Json | Set-Content -LiteralPath $done -Encoding UTF8
        }
    }
}
