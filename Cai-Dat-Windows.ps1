param(
    [switch] $CheckOnly,
    [switch] $UpdateYouTube
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$pythonVersion = '3.12.16'
$nodeVersion = '24.22.3'
$pythonArchiveName = "cpython-$pythonVersion+20261124-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
$nodeArchiveName = "node-v$nodeVersion-win-x64.zip"
$pythonUrl = "https://github.com/astral-sh/python-build-standalone/releases/download/20261124/$pythonArchiveName"
$nodeUrl = "https://nodejs.org/dist/v$nodeVersion/$nodeArchiveName"
$pythonSha = '96694b50dcfde13d56e40346ddaa552a9cd650290e9b933cecf83c1d82226960'
$nodeSha = 'e612af99f626ab415ea225af6bce5c971feb448cb5cae250bb1c3fa50c5f7d9f'

function Invoke-Required {
    param([string] $Executable, [string[]] $Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$([IO.Path]::GetFileName($Executable)) failed (code $LASTEXITCODE). See the message above."
    }
}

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
    if ((Test-Path -LiteralPath $Destination -PathType Leaf) -and
        ((Get-Sha256 -Path $Destination) -eq $Sha)) {
        return
    }
    $partial = "$Destination.part"
    try {
        Invoke-WebRequest -Uri $Url -OutFile $partial -UseBasicParsing -TimeoutSec 240
        if ((Get-Sha256 -Path $partial) -ne $Sha) {
            throw "SHA-256 mismatch for $([IO.Path]::GetFileName($Destination)). Run setup again."
        }
        Move-Item -LiteralPath $partial -Destination $Destination -Force
    } finally {
        if (Test-Path -LiteralPath $partial -PathType Leaf) {
            Remove-Item -LiteralPath $partial -Force
        }
    }
}

function Install-VisualCpp {
    param([string] $Directory)
    $installer = Join-Path $Directory 'vc_redist.x64.exe'
    Write-Host 'Windows can ask permission to install Microsoft Visual C++ Runtime. Choose Yes to continue.'
    Invoke-WebRequest -UseBasicParsing -TimeoutSec 180 -Uri 'https://aka.ms/vc14/vc_redist.x64.exe' -OutFile $installer
    $signature = Get-AuthenticodeSignature -LiteralPath $installer
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch '(^|,\s*)CN=Microsoft Corporation(,|$)') {
        throw 'The Microsoft Visual C++ installer signature could not be verified.'
    }
    $process = Start-Process -FilePath $installer -ArgumentList '/install', '/quiet', '/norestart' -Verb RunAs -WindowStyle Hidden -Wait -PassThru
    if ($process.ExitCode -in 1641, 3010) {
        throw 'Restart Windows, then run Mo-Long-Tieng-Viet.cmd again to finish setup.'
    }
    if ($process.ExitCode -notin 0, 1638) {
        throw "Microsoft Visual C++ setup failed (code $($process.ExitCode))."
    }
}

$lock = $null
try {
    $architecture = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    if ($architecture -ne 'AMD64' -or [Environment]::OSVersion.Version.Major -lt 10) {
        throw 'This package needs Windows 10 or Windows 11, 64-bit Intel/AMD.'
    }
    $tar = Join-Path $env:SystemRoot 'System32\tar.exe'
    if (-not (Test-Path -LiteralPath $tar -PathType Leaf)) {
        throw 'Windows tar.exe is missing. Install Windows updates and run setup again.'
    }
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $installRoot = if ($env:LONGTIENGVIET_SETUP_ROOT) { $env:LONGTIENGVIET_SETUP_ROOT } else { Join-Path $env:LOCALAPPDATA 'LongTiengViet-Windows' }
    $installRoot = [IO.Path]::GetFullPath($installRoot)
    # tar.exe only takes ANSI paths. A profile folder with letters outside the system code page gets an ASCII root instead.
    $ansi = [Text.Encoding]::GetEncoding([int](Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Nls\CodePage').ACP)
    if ($ansi.GetString($ansi.GetBytes($installRoot)) -ne $installRoot) {
        Write-Host 'The profile folder has letters the Windows tar tool cannot read. Installing to ProgramData instead.'
        $installRoot = Join-Path $env:ProgramData 'LongTiengViet-Windows'
    }
    $desktopData = Join-Path $env:LOCALAPPDATA 'LongTiengViet'
    # VideoVietDub-Setup.exe records its data folder next to the app; reuse that environment (e.g. --update-youtube).
    $dataFolder = Join-Path $PSScriptRoot '.data-folder'
    if ((Test-Path -LiteralPath $dataFolder -PathType Leaf) -and -not $env:LONGTIENGVIET_DATA) {
        $env:LONGTIENGVIET_DATA = (Get-Content -LiteralPath $dataFolder -Raw).Trim()
    }
    $dataDir = if ($env:LONGTIENGVIET_DATA) {
        $env:LONGTIENGVIET_DATA
    } elseif (-not $env:LONGTIENGVIET_SETUP_ROOT -and (Test-Path -LiteralPath $desktopData -PathType Container)) {
        $desktopData
    } else {
        Join-Path $installRoot 'data'
    }
    $existingVenv = if ($env:LONGTIENGVIET_VENV) { $env:LONGTIENGVIET_VENV } else { Join-Path $dataDir 'venv' }
    $reuseExisting = (Test-Path -LiteralPath (Join-Path $existingVenv '.longtiengviet-deps-v3') -PathType Leaf) -and
        (Test-Path -LiteralPath (Join-Path $existingVenv 'Scripts\python.exe') -PathType Leaf) -and
        (Test-Path -LiteralPath (Join-Path $existingVenv 'Scripts\pythonw.exe') -PathType Leaf)
    $downloads = Join-Path $installRoot 'downloads'
    New-Item -ItemType Directory -Path $downloads -Force | Out-Null
    try {
        $lock = [IO.File]::Open((Join-Path $installRoot 'setup.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    } catch [IO.IOException] {
        throw 'Setup is already running. Wait for it to finish, then open the app.'
    }

    $pythonDir = Join-Path $installRoot "python-$pythonVersion"
    $python = Join-Path $pythonDir 'python\python.exe'
    $pythonReady = Join-Path $pythonDir '.ready'
    if (-not $reuseExisting -and (-not (Test-Path -LiteralPath $python -PathType Leaf) -or
        -not (Test-Path -LiteralPath $pythonReady -PathType Leaf))) {
        Write-Host '[1/4] Dang tai va chuan bi Python...'
        $archive = Join-Path $downloads $pythonArchiveName
        Download-Verified -Url $pythonUrl -Destination $archive -Sha $pythonSha
        # Restore missing files in this versioned app directory if an earlier extraction stopped.
        New-Item -ItemType Directory -Path $pythonDir -Force | Out-Null
        Invoke-Required -Executable $tar -Arguments @('-xzf', $archive, '-C', $pythonDir)
        Invoke-Required -Executable $python -Arguments @('-I', '-c', 'import ssl, sqlite3, venv')
        New-Item -ItemType File -Path $pythonReady -Force | Out-Null
    }

    $nodeDir = Join-Path $installRoot "node-$nodeVersion"
    $node = Join-Path $nodeDir 'node.exe'
    $bundledNode = Join-Path $PSScriptRoot 'node.exe'
    if (Test-Path -LiteralPath $bundledNode -PathType Leaf) {
        $node = $bundledNode
    } elseif ($reuseExisting) {
        $candidate = Get-Command node.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($candidate) {
            $version = & $candidate.Source --version
            if ($LASTEXITCODE -eq 0 -and $version -match '^v(\d+)\.' -and [int]$Matches[1] -ge 22) {
                $node = $candidate.Source
            }
        }
    }
    if (-not (Test-Path -LiteralPath $node -PathType Leaf)) {
        Write-Host '[2/4] Dang tai Node.js de xu ly link YouTube...'
        $archive = Join-Path $downloads $nodeArchiveName
        Download-Verified -Url $nodeUrl -Destination $archive -Sha $nodeSha
        New-Item -ItemType Directory -Path $nodeDir -Force | Out-Null
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zip = [IO.Compression.ZipFile]::OpenRead($archive)
        $temporary = Join-Path $nodeDir 'node.partial.exe'
        try {
            $entry = $zip.GetEntry("node-v$nodeVersion-win-x64/node.exe")
            if ($null -eq $entry) { throw 'node.exe was not found in the verified release archive.' }
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $temporary, $true)
            Invoke-Required -Executable $temporary -Arguments @('--version')
            Move-Item -LiteralPath $temporary -Destination $node -Force
        } finally {
            $zip.Dispose()
            if (Test-Path -LiteralPath $temporary -PathType Leaf) { Remove-Item -LiteralPath $temporary -Force }
        }
    }

    $requirements = Join-Path $PSScriptRoot 'requirements-win-x64.txt'
    $revision = (Get-Sha256 -Path $requirements).Substring(0, 12)
    $venv = if ($reuseExisting) { $existingVenv } else { Join-Path $installRoot "venv-$pythonVersion-$revision" }
    $venvPython = Join-Path $venv 'Scripts\python.exe'
    $venvPythonw = Join-Path $venv 'Scripts\pythonw.exe'
    $ready = Join-Path $venv '.ready'
    $activate = -not $reuseExisting -and (-not (Test-Path -LiteralPath $ready -PathType Leaf) -or
        -not (Test-Path -LiteralPath $venvPython -PathType Leaf) -or -not (Test-Path -LiteralPath $venvPythonw -PathType Leaf))
    # setup_offline.py stores the requirements hash it installed; a reused environment built for an older
    # requirements file (a dependency was added since) is topped up, instead of failing inside the app later.
    $lockMarker = Join-Path $venv '.lockhash'
    $installed = if (Test-Path -LiteralPath $lockMarker -PathType Leaf) { ([string](Get-Content -LiteralPath $lockMarker -Raw)).Trim() } else { '' }
    $refresh = $reuseExisting -and $installed -ne $revision
    if ($activate -or $refresh) {
        if ($activate) {
            Write-Host '[3/4] Dang cai thu vien va FFmpeg. Lan dau co the mat vai phut...'
            Invoke-Required -Executable $python -Arguments @('-I', '-m', 'venv', $venv)
        } else {
            Write-Host '[3/4] Dang cap nhat thu vien theo requirements-win-x64.txt moi...'
        }
        Invoke-Required -Executable $venvPython -Arguments @('-I', '-m', 'pip', '--isolated', 'install',
            '--disable-pip-version-check', '--no-compile', '--only-binary=:all:', '-r', $requirements)
        [IO.File]::WriteAllText($lockMarker, $revision)
    }
    # The app is a package under src\; a .pth file in the venv puts it on sys.path, so no pip install is needed.
    # Written on every run: an environment reused from an earlier version must see the package too.
    $sitePackages = Join-Path $venv 'Lib\site-packages'
    New-Item -ItemType Directory -Path $sitePackages -Force | Out-Null
    [IO.File]::WriteAllText((Join-Path $sitePackages 'videovietdub.pth'), ((Join-Path $PSScriptRoot 'src') + "`r`n"))
    if ($UpdateYouTube) {
        Invoke-Required -Executable $venvPython -Arguments @('-I', '-m', 'pip', '--isolated', 'install',
            '--disable-pip-version-check', '--upgrade', '--only-binary=:all:', 'yt-dlp[default]')
    }

    $env:PATH = "$(Split-Path -Parent $node);$env:PATH"
    $env:LONGTIENGVIET_DATA = $dataDir
    $env:PYTHONUTF8 = '1'
    $env:PYTHONDONTWRITEBYTECODE = '1'
    if ($activate -or $refresh -or $CheckOnly -or $UpdateYouTube) {
        Write-Host '[4/4] Dang kiem tra moi truong...'
        Invoke-Required -Executable $venvPython -Arguments @('-I', '-m', 'pip', 'check')
        # No sys.path insert here: the probe proves the .pth file exposes the package exactly as the app will.
        $probe = @'
import subprocess
import sys
import videovietdub.runtime as runtime
runtime.use_bundled_vc_runtime()
try:
    import av, ctranslate2, onnxruntime, faster_whisper, sentencepiece, edge_tts, imageio_ffmpeg, piper, vig2p, yt_dlp
    from PySide6 import QtWidgets
    import videovietdub.core, videovietdub.ui.mainwindow
except (ImportError, OSError) as error:
    if 'DLL load failed' not in str(error) and getattr(error, 'winerror', None) not in (126, 127):
        raise
    print(error, file=sys.stderr)
    sys.exit(42)
app = QtWidgets.QApplication([])
app.quit()
subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-version'], stdout=subprocess.DEVNULL, check=True)
print('Python', sys.version.split()[0], '| Qt, FFmpeg, and native packages OK')
'@
        & $venvPython -I -X utf8 -c $probe
        if ($LASTEXITCODE -eq 42) {
            Install-VisualCpp -Directory $downloads
            Invoke-Required -Executable $venvPython -Arguments @('-I', '-X', 'utf8', '-c', $probe)
        } elseif ($LASTEXITCODE -ne 0) {
            throw "Environment check failed (code $LASTEXITCODE). See the message above."
        }
        Invoke-Required -Executable $node -Arguments @('--version')
        if (-not $reuseExisting) { New-Item -ItemType File -Path $ready -Force | Out-Null }
    }
    if ($CheckOnly -or $UpdateYouTube) {
        Write-Host "San sang. Python rieng: $venvPython"
        Write-Host "Du lieu du an: $dataDir"
    } else {
        # -B keeps __pycache__ out of src\; the package is found through the .pth file written above.
        Start-Process -FilePath $venvPythonw -ArgumentList '-X', 'utf8', '-B', '-m', 'videovietdub' -WorkingDirectory $PSScriptRoot
    }
} catch {
    [Console]::Error.WriteLine("Long Tieng Viet: $($_.Exception.Message)")
    exit 1
} finally {
    if ($null -ne $lock) { $lock.Dispose() }
}
