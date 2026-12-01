param(
    [string] $InstallerPath,
    [string] $OutputDir = [Environment]::GetFolderPath('Desktop'),
    [switch] $Portable,
    [switch] $ChooseInstaller
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$keep = @(
    'Mo-Long-Tieng-Viet.cmd', 'Cai-Dat-Windows.ps1', 'requirements-win-x64.txt', 'HUONG-DAN.md',
    'src/videovietdub/__main__.py', 'src/videovietdub/app.py', 'src/videovietdub/runtime/paths.py',
    'src/videovietdub/tts/vieneu_worker.py'
)
# Development-only files stay out of the ZIP; everything else git tracks is shipped.
$skip = '^(tests/|\.github/|installer/|docs/|tools/)|^(\.gitattributes|\.gitignore|pyproject\.toml|Dong-Goi-Zip\.(ps1|cmd)|Xay-Dung-Setup\.(ps1|cmd)|assets/)'
$runtimeDlls = @(
    'concrt140.dll', 'msvcp140.dll', 'msvcp140_1.dll', 'msvcp140_2.dll', 'msvcp140_atomic_wait.dll',
    'msvcp140_codecvt_ids.dll', 'vcruntime140.dll', 'vcruntime140_1.dll'
)

function Get-Sha256([IO.Stream] $Stream) {
    $hasher = [Security.Cryptography.SHA256]::Create()
    try {
        return [BitConverter]::ToString($hasher.ComputeHash($Stream)).Replace('-', '')
    } finally {
        $hasher.Dispose()
    }
}

try {
    $output = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDir)
    New-Item -ItemType Directory -Path $output -Force | Out-Null
    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem

    if (-not $Portable) {
        if (-not $InstallerPath) {
            $candidates = @(
                (Join-Path ([Environment]::GetFolderPath('Desktop')) 'VideoVietDub-Setup.exe'),
                (Join-Path $PSScriptRoot 'VideoVietDub-Setup.exe')
            )
            $InstallerPath = $candidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
                Select-Object -First 1
        }
        if (-not $InstallerPath -and $ChooseInstaller) {
            Add-Type -AssemblyName System.Windows.Forms
            $picker = New-Object System.Windows.Forms.OpenFileDialog
            try {
                $picker.Title = 'Choose VideoVietDub-Setup.exe'
                $picker.Filter = 'Windows installer (*.exe)|*.exe'
                $picker.InitialDirectory = [Environment]::GetFolderPath('Desktop')
                if ($picker.ShowDialog() -ne [System.Windows.Forms.DialogResult]::OK) {
                    Write-Host 'Packing cancelled.'
                    return
                }
                $InstallerPath = $picker.FileName
            } finally {
                $picker.Dispose()
            }
        }
        if (-not $InstallerPath) {
            throw 'VideoVietDub-Setup.exe was not found on Desktop or next to this script. Pass -InstallerPath.'
        }
        if (-not (Test-Path -LiteralPath $InstallerPath -PathType Leaf)) {
            throw "Installer file was not found: $InstallerPath"
        }
        $installer = Get-Item -LiteralPath $InstallerPath
        if ($installer.Extension -ne '.exe' -or ([string] $installer.VersionInfo.ProductName).Trim() -ne 'VideoVietDub') {
            throw 'Select the VideoVietDub installer executable.'
        }

        $zip = Join-Path $output 'VideoVietDub-Setup.zip'
        if (Test-Path -LiteralPath $zip) {
            $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
            $zip = Join-Path $output "VideoVietDub-Setup-$stamp.zip"
        }
        $partial = Join-Path $output ('.VideoVietDub-' + [Guid]::NewGuid().ToString('N') + '.tmp')
        $sourceStream = [IO.File]::OpenRead($installer.FullName)
        try {
            $sourceHash = Get-Sha256 $sourceStream
        } finally {
            $sourceStream.Dispose()
        }
        try {
            $archive = [IO.Compression.ZipFile]::Open($partial, [IO.Compression.ZipArchiveMode]::Create)
            try {
                # Inno Setup already compresses its payload.
                [void] [IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
                    $archive, $installer.FullName, 'VideoVietDub-Setup.exe', [IO.Compression.CompressionLevel]::NoCompression)
            } finally {
                $archive.Dispose()
            }

            $archive = [IO.Compression.ZipFile]::OpenRead($partial)
            try {
                $entry = $archive.GetEntry('VideoVietDub-Setup.exe')
                $stream = $entry.Open()
                try {
                    $archiveHash = Get-Sha256 $stream
                } finally {
                    $stream.Dispose()
                }
            } finally {
                $archive.Dispose()
            }
            if ($archiveHash -ne $sourceHash) { throw 'The installer in the ZIP does not match the input file.' }
            [IO.File]::Move($partial, $zip)
        } finally {
            [IO.File]::Delete($partial)
        }
        Write-Host "ZIP ready: $zip"
        Write-Host "Installer SHA-256: $sourceHash"
        return
    }

    $source = $PSScriptRoot
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        throw 'Git is needed to list the application files. Run this script from the project folder on the development PC.'
    }
    $tracked = @(& git -C $source ls-files)
    if ($LASTEXITCODE -ne 0 -or -not $tracked) {
        throw 'Could not list the project files with git.'
    }
    $files = @($tracked | Where-Object { $_ -notmatch $skip })
    $missing = @($keep | Where-Object { $files -notcontains $_ })
    if ($missing) { throw ('Missing files: ' + ($missing -join ', ')) }
    $extra = @($files | Where-Object { $keep -notcontains $_ })
    if ($extra) { Write-Host ('Also packaging: ' + ($extra -join ', ')) }
    $changes = @(& git -C $source status --short -- $files)
    if ($changes) {
        Write-Host 'WARNING: packaging uncommitted changes:'
        $changes | ForEach-Object { Write-Host "  $_" }
    }

    $tempRoot = (Resolve-Path -LiteralPath ([IO.Path]::GetTempPath())).ProviderPath.TrimEnd('\')
    $stage = Join-Path $tempRoot ('LongTiengViet-pack-' + [Guid]::NewGuid().ToString('N'))
    $app = Join-Path $stage 'LongTiengViet'
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    New-Item -ItemType Directory -Path $app -Force | Out-Null
    try {
        foreach ($file in $files) {
            $target = Join-Path $app $file
            $directory = Split-Path -Parent $target
            if (-not (Test-Path -LiteralPath $directory)) {
                New-Item -ItemType Directory -Path $directory -Force | Out-Null
            }
            if ($file -match '\.(cmd|ps1)$') {
                # cmd.exe misparses LF-only batch files, and PowerShell 5.1 reads BOM-less files as ANSI.
                $text = [IO.File]::ReadAllText((Join-Path $source $file))
                if ($text -match '[^\x00-\x7F]') { Write-Host "WARNING: $file contains non-ASCII characters." }
                [IO.File]::WriteAllText($target, ($text -replace "`r?`n", "`r`n"), $utf8)
            } else {
                Copy-Item -LiteralPath (Join-Path $source $file) -Destination $target
            }
        }

        # Ship the Visual C++ Runtime next to the app so a new PC needs no admin prompt.
        $runtimeDir = Join-Path $app 'vc-runtime'
        $copied = 0
        foreach ($dll in $runtimeDlls) {
            $origin = Join-Path (Join-Path $env:SystemRoot 'System32') $dll
            if (Test-Path -LiteralPath $origin -PathType Leaf) {
                if (-not (Test-Path -LiteralPath $runtimeDir)) {
                    New-Item -ItemType Directory -Path $runtimeDir -Force | Out-Null
                }
                Copy-Item -LiteralPath $origin -Destination (Join-Path $runtimeDir $dll)
                $copied++
            }
        }
        if ($copied -eq $runtimeDlls.Count) {
            Write-Host "Visual C++ Runtime bundled ($copied DLLs): a new PC will not ask for admin rights."
        } else {
            Write-Host "WARNING: found only $copied of $($runtimeDlls.Count) runtime DLLs in System32." + `
                ' A new PC may ask for admin rights once to install the Visual C++ Runtime.'
        }

        $zip = Join-Path $output ('LongTiengViet-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.zip')
        [IO.Compression.ZipFile]::CreateFromDirectory($stage, $zip, [IO.Compression.CompressionLevel]::Optimal, $false)
        $size = [Math]::Round((Get-Item -LiteralPath $zip).Length / 1MB, 1)
        Write-Host ''
        Write-Host "ZIP ready ($size MB): $zip"
        Write-Host 'It holds one folder named LongTiengViet. Send this file; do not zip the project folder by hand.'
    } finally {
        $staged = Get-Item -LiteralPath $stage -ErrorAction SilentlyContinue
        if ($staged -and $staged.FullName -eq $stage -and $staged.Parent.FullName.TrimEnd('\') -eq $tempRoot -and
            -not ($staged.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            Remove-Item -LiteralPath $staged.FullName -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
} catch {
    [Console]::Error.WriteLine("Long Tieng Viet: $($_.Exception.Message)")
    exit 1
}
