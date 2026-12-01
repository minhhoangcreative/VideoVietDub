param(
    [string] $OutputDir = [Environment]::GetFolderPath('Desktop'),
    [string] $BuildRoot = (Join-Path $env:LOCALAPPDATA 'VideoVietDub-build'),
    [string] $Compiler = ''
)
# Builds VideoVietDub-Setup.exe: per-user Inno Setup package with Python, Node, the pinned wheels and the app.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

# Everything git tracks ships except development-only files; the icon and setup_offline.py are copied explicitly below.
$exclude = '^(tests/|\.github/|installer/|docs/|tools/)|^(\.gitattributes|\.gitignore|pyproject\.toml|Dong-Goi-Zip\.(ps1|cmd)|Xay-Dung-Setup\.(ps1|cmd)|assets/)'
$runtimeDlls = @('vcruntime140.dll', 'vcruntime140_1.dll', 'msvcp140.dll', 'msvcp140_1.dll', 'msvcp140_2.dll',
                 'msvcp140_atomic_wait.dll', 'msvcp140_codecvt_ids.dll', 'concrt140.dll')

function Get-Sha256 {
    param([string] $Path)
    $stream = [IO.File]::OpenRead($Path)
    $hasher = [Security.Cryptography.SHA256]::Create()
    try {
        return [BitConverter]::ToString($hasher.ComputeHash($stream)).Replace('-', '').ToLowerInvariant()
    } finally {
        $hasher.Dispose()
        $stream.Dispose()
    }
}

function Download-Verified {
    param([string] $Url, [string] $Destination, [string] $Sha)
    if ((Test-Path -LiteralPath $Destination -PathType Leaf) -and ((Get-Sha256 -Path $Destination) -eq $Sha)) {
        return
    }
    Write-Host "Downloading $([IO.Path]::GetFileName($Destination))..."
    $partial = "$Destination.part"
    try {
        Invoke-WebRequest -Uri $Url -OutFile $partial -UseBasicParsing -TimeoutSec 240
        if ((Get-Sha256 -Path $partial) -ne $Sha) {
            throw "SHA-256 mismatch for $([IO.Path]::GetFileName($Destination)). Run the build again."
        }
        Move-Item -LiteralPath $partial -Destination $Destination -Force
    } finally {
        if (Test-Path -LiteralPath $partial -PathType Leaf) { Remove-Item -LiteralPath $partial -Force }
    }
}

function Remove-BuildSubfolder {
    param([string] $Root, [string] $Name)
    $target = Get-Item -LiteralPath (Join-Path $Root $Name) -ErrorAction SilentlyContinue
    if (-not $target) { return }
    if (-not $target.PSIsContainer -or $target.Parent.FullName.TrimEnd('\') -ne $Root.TrimEnd('\') -or
        ($target.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Cannot safely clean this build directory: $($target.FullName)"
    }
    Remove-Item -LiteralPath $target.FullName -Recurse -Force
}

function Find-Compiler {
    if ($Compiler) { return $Compiler }
    $candidates = @()
    $uninstall = 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall',
                 'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall',
                 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall'
    foreach ($root in $uninstall) {
        Get-ItemProperty "$root\*" -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like 'Inno Setup*' } |
            ForEach-Object { if ($_.InstallLocation) { $candidates += (Join-Path $_.InstallLocation 'ISCC.exe') } }
    }
    $candidates += Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'
    if (${env:ProgramFiles(x86)}) { $candidates += Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe' }
    if ($env:ProgramFiles) { $candidates += Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe' }
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { return $candidate }
    }
    throw 'Inno Setup compiler (ISCC.exe) was not found. Install it with: winget install --id JRSoftware.InnoSetup -e  (or pass -Compiler <path>)'
}

try {
    $source = $PSScriptRoot
    $iscc = Find-Compiler
    $build = [IO.Path]::GetFullPath($BuildRoot)
    $output = [IO.Path]::GetFullPath($OutputDir)
    # tar.exe, which extracts Python, only takes ANSI paths.
    $ansi = [Text.Encoding]::GetEncoding([int](Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Nls\CodePage').ACP)
    if ($ansi.GetString($ansi.GetBytes($build)) -ne $build) { throw "Build root must only use letters of the system code page: $build" }
    foreach ($name in 'downloads', 'python', 'wheels', 'app') {
        New-Item -ItemType Directory -Path (Join-Path $build $name) -Force | Out-Null
    }
    New-Item -ItemType Directory -Path $output -Force | Out-Null
    Write-Host "Compiler: $iscc"
    Write-Host "Build root: $build"

    # Python and Node come from the same pinned archives as the ZIP installer, read from its script.
    $installerText = Get-Content -LiteralPath (Join-Path $source 'Cai-Dat-Windows.ps1') -Raw
    $pins = @{}
    foreach ($name in 'pythonVersion', 'pythonUrl', 'pythonSha', 'pythonArchiveName', 'nodeVersion', 'nodeUrl', 'nodeSha', 'nodeArchiveName') {
        $match = [regex]::Match($installerText, "\`$$name = ['`"]([^'`"]+)['`"]")
        if (-not $match.Success) { throw "Could not read `$$name from Cai-Dat-Windows.ps1" }
        $pins[$name] = $match.Groups[1].Value
    }
    # Archive names and URLs interpolate the version variables inside the installer script.
    $pins.pythonArchiveName = $pins.pythonArchiveName.Replace('$pythonVersion', $pins.pythonVersion)
    $pins.nodeArchiveName = $pins.nodeArchiveName.Replace('$nodeVersion', $pins.nodeVersion)
    $pins.pythonUrl = $pins.pythonUrl.Replace('$pythonArchiveName', $pins.pythonArchiveName)
    $pins.nodeUrl = $pins.nodeUrl.Replace('$nodeVersion', $pins.nodeVersion).Replace('$nodeArchiveName', $pins.nodeArchiveName)
    Write-Host "Pinned: $($pins.pythonArchiveName) | $($pins.nodeArchiveName)"
    $downloads = Join-Path $build 'downloads'
    $pythonArchive = Join-Path $downloads $pins.pythonArchiveName
    $nodeArchive = Join-Path $downloads $pins.nodeArchiveName
    Download-Verified -Url $pins.pythonUrl -Destination $pythonArchive -Sha $pins.pythonSha
    Download-Verified -Url $pins.nodeUrl -Destination $nodeArchive -Sha $pins.nodeSha

    $pythonDir = Join-Path $build 'python'
    $pythonExe = Join-Path $pythonDir 'python\python.exe'
    if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
        Write-Host 'Extracting Python...'
        Remove-BuildSubfolder -Root $build -Name 'python'
        New-Item -ItemType Directory -Path $pythonDir -Force | Out-Null
        & (Join-Path $env:SystemRoot 'System32\tar.exe') -xzf $pythonArchive -C $pythonDir
        if ($LASTEXITCODE -ne 0) { throw "tar.exe failed (code $LASTEXITCODE)." }
    }
    & $pythonExe -I -c 'import sys; print(sys.version.split()[0])'
    if ($LASTEXITCODE -ne 0) { throw 'The bundled Python does not start.' }

    $nodeExe = Join-Path $build 'node.exe'
    $nodeLicense = Join-Path $build 'node-LICENSE.txt'
    if (-not (Test-Path -LiteralPath $nodeExe -PathType Leaf) -or
        -not (Test-Path -LiteralPath $nodeLicense -PathType Leaf)) {
        Write-Host 'Extracting Node.js binary and license...'
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zip = [IO.Compression.ZipFile]::OpenRead($nodeArchive)
        try {
            $prefix = "node-v$($pins.nodeVersion)-win-x64"
            $entry = $zip.GetEntry("$prefix/node.exe")
            $license = $zip.GetEntry("$prefix/LICENSE")
            if ($null -eq $entry -or $null -eq $license) { throw 'Node.js or its license is missing from the release archive.' }
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $nodeExe, $true)
            [IO.Compression.ZipFileExtensions]::ExtractToFile($license, $nodeLicense, $true)
        } finally {
            $zip.Dispose()
        }
    }
    & $nodeExe --version
    if ($LASTEXITCODE -ne 0) { throw 'The bundled node.exe does not start.' }

    # Wheels for the main CPU runtime; VieNeu dependencies and all models stay on demand.
    $lock = Join-Path $source 'requirements-win-x64.txt'
    $lockHash = (Get-Sha256 -Path $lock).Substring(0, 12)
    $wheels = Join-Path $build 'wheels'
    $stamp = Join-Path $wheels '.lockhash'
    if (-not (Test-Path -LiteralPath $stamp -PathType Leaf) -or (Get-Content -LiteralPath $stamp -Raw).Trim() -ne $lockHash) {
        Write-Host 'Downloading wheels listed in requirements-win-x64.txt...'
        Get-ChildItem -LiteralPath $wheels -Filter *.whl | Remove-Item -Force
        & $pythonExe -I -m pip --isolated download --disable-pip-version-check --only-binary=:all: -r $lock -d $wheels
        if ($LASTEXITCODE -ne 0) { throw "pip download failed (code $LASTEXITCODE)." }
        Set-Content -LiteralPath $stamp -Value $lockHash
    } else {
        Write-Host "Wheels already staged for lock $lockHash."
    }

    $app = Join-Path $build 'app'
    Remove-BuildSubfolder -Root $build -Name 'app'
    New-Item -ItemType Directory -Path $app -Force | Out-Null
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw 'Git is needed to list the application files.' }
    $tracked = @(& git -C $source ls-files)
    if ($LASTEXITCODE -ne 0 -or -not $tracked) { throw 'Could not list the project files with git.' }
    $files = @($tracked | Where-Object { $_ -notmatch $exclude })
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    foreach ($file in $files) {
        $target = Join-Path $app $file
        $directory = Split-Path -Parent $target
        if (-not (Test-Path -LiteralPath $directory)) { New-Item -ItemType Directory -Path $directory -Force | Out-Null }
        if ($file -match '\.(cmd|ps1)$') {
            # cmd.exe misparses LF-only batch files, and PowerShell 5.1 reads BOM-less files as ANSI.
            $text = [IO.File]::ReadAllText((Join-Path $source $file))
            [IO.File]::WriteAllText($target, ($text -replace "`r?`n", "`r`n"), $utf8)
        } else {
            Copy-Item -LiteralPath (Join-Path $source $file) -Destination $target
        }
    }
    Copy-Item -LiteralPath (Join-Path $source 'installer\setup_offline.py') -Destination $app
    Copy-Item -LiteralPath (Join-Path $source 'assets\app_icon.ico') -Destination $app
    $vc = Join-Path $app 'vc-runtime'
    New-Item -ItemType Directory -Path $vc -Force | Out-Null
    $copied = 0
    foreach ($dll in $runtimeDlls) {
        $origin = Join-Path (Join-Path $env:SystemRoot 'System32') $dll
        if (Test-Path -LiteralPath $origin -PathType Leaf) {
            Copy-Item -LiteralPath $origin -Destination (Join-Path $vc $dll)
            $copied++
        }
    }
    if ($copied -ne $runtimeDlls.Count) { throw "Found only $copied of $($runtimeDlls.Count) Visual C++ runtime DLLs in System32." }
    Write-Host "Staged $($files.Count) application files, setup_offline.py, the icon and $copied runtime DLLs."

    $version = (& git -C $source log -1 --format=%cd --date=format:%Y.%m.%d).Trim()
    $iss = Join-Path $build 'VideoVietDub.iss'
    [IO.File]::WriteAllText($iss, [IO.File]::ReadAllText((Join-Path $source 'installer\LongTiengViet.iss')), (New-Object System.Text.UTF8Encoding($true)))
    Write-Host "Compiling VideoVietDub-Setup.exe $version (solid LZMA2, several minutes)..."
    & $iscc /Qp "/DAppVersion=$version" "/DAppVersionNumeric=$version.0" "/DBuildRoot=$build" "/DOutputDir=$output" $iss
    if ($LASTEXITCODE -ne 0) { throw "ISCC failed (code $LASTEXITCODE)." }

    $setup = Join-Path $output 'VideoVietDub-Setup.exe'
    $size = [Math]::Round((Get-Item -LiteralPath $setup).Length / 1MB, 1)
    Write-Host ''
    Write-Host "Setup ready ($size MB): $setup"
    Write-Host ('SHA-256: ' + (Get-Sha256 -Path $setup))
} catch {
    [Console]::Error.WriteLine("VideoVietDub build: $($_.Exception.Message)")
    exit 1
}
