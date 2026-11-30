param([string]$WebotsExe, [switch]$Smoke, [switch]$RecordDemo)
$ErrorActionPreference = 'Stop'
if ($Smoke -and $RecordDemo) { throw 'Use either -Smoke or -RecordDemo.' }
$root = $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$world = Join-Path $root 'worlds\aquaprobe.wbt'
$controller = Join-Path $root 'controllers\aquaprobe_supervisor'
foreach ($file in @($python, $world, (Join-Path $controller 'aquaprobe_supervisor.py'), (Join-Path $root 'hydraulics.py'))) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Required project file missing: $file" }
}
if (-not $WebotsExe) {
    $app = Get-Command webots.exe -ErrorAction SilentlyContinue
    $uninstallKeys = @(
        'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
    )
    $locations = @($env:WEBOTS_HOME, (Join-Path $env:ProgramFiles 'Webots'))
    $locations += Get-ItemProperty $uninstallKeys -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -like 'Webots*' } | ForEach-Object { $_.InstallLocation }
    $candidates = @()
    if ($app) { $candidates += $app.Source }
    foreach ($location in $locations) {
        if ($location) {
            $candidates += (Join-Path $location 'msys64\mingw64\bin\webots.exe')
            $candidates += (Join-Path $location 'webots.exe')
        }
    }
    $WebotsExe = $candidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
}
if (-not $WebotsExe -or -not (Test-Path -LiteralPath $WebotsExe -PathType Leaf)) {
    throw 'Webots executable not found. Supply -WebotsExe with its installed path.'
}
$wntrVersion = & $python -c 'import wntr, numpy, scipy; print(wntr.__version__)'
if ($LASTEXITCODE -ne 0) { throw 'Project Python could not import WNTR, NumPy and SciPy.' }
Write-Host "WNTR $wntrVersion"
# Webots reads the controller-local runtime.ini on every launch.
$ini = Join-Path $controller 'runtime.ini'
Set-Content -LiteralPath $ini -Encoding ASCII -Value @('[python]', ('COMMAND = "' + $python.Replace('\','/') + '"'))
$launchArgs = @('--mode=fast', '--batch', '--stdout', '--stderr', '--fullscreen')
if ($RecordDemo) {
    $encoder = Join-Path (Split-Path -Parent $WebotsExe) 'ffmpeg.exe'
    if (-not (Test-Path -LiteralPath $encoder)) {
        $encoder = (Get-Command ffmpeg.exe -ErrorAction Stop).Source
    }
    $framesFolder = Join-Path $root ('results\demo_frames_' + [guid]::NewGuid().ToString('N'))
    New-Item -Path $framesFolder -ItemType Directory -Force | Out-Null
    $env:AQUAPROBE_RECORD = $framesFolder
} elseif (-not $Smoke) {
    $env:AQUAPROBE_REALTIME = '1'
}
if ($Smoke) {
    $env:AQUAPROBE_SMOKE = '1'
    $launchArgs = @('--mode=fast', '--batch', '--stdout', '--stderr', '--minimize')
    if ($env:AQUAPROBE_CAPTURE) {
        $launchArgs = @('--mode=fast', '--batch', '--stdout', '--stderr', '--fullscreen')
    }
}
$launchArgs += ('"' + $world + '"')
try {
    if ($Smoke) {
        if ($env:AQUAPROBE_CAPTURE) {
            $p = Start-Process -FilePath $WebotsExe -ArgumentList $launchArgs -WorkingDirectory $root -Wait -PassThru
        } else {
            $p = Start-Process -FilePath $WebotsExe -ArgumentList $launchArgs -WorkingDirectory $root -Wait -PassThru -WindowStyle Hidden
        }
        exit $p.ExitCode
    }
    $p = Start-Process -FilePath $WebotsExe -ArgumentList $launchArgs -WorkingDirectory $root -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "Webots exited with code $($p.ExitCode)." }
    if ($RecordDemo) {
        if (-not (Test-Path -LiteralPath (Join-Path $framesFolder 'complete.txt'))) {
            throw "Webots did not finish capturing the demo. Any captured frames are in $framesFolder."
        }
        $movie = Join-Path $root 'results\aquaprobe_demo.mp4'
        $codecDirectory = Join-Path (Split-Path -Parent $encoder) 'cpp'
        if (-not (Test-Path -LiteralPath $codecDirectory -PathType Container)) {
            $codecDirectory = Split-Path -Parent $encoder
        }
        Push-Location -LiteralPath $codecDirectory
        try {
            & $encoder -hide_banner -loglevel error -y -framerate 125/16 -i (Join-Path $framesFolder '%05d.jpg') -vf 'scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1920:1080:(ow-iw)/2:(oh-ih)/2' -pix_fmt yuv420p -c:v libx264 -crf 18 -movflags +faststart $movie
            if ($LASTEXITCODE -ne 0) { throw "Video encoding failed. Captured frames are in $framesFolder." }
        } finally {
            Pop-Location
        }
        Get-ChildItem -LiteralPath $framesFolder -File | ForEach-Object { Remove-Item -LiteralPath $_.FullName }
        Remove-Item -LiteralPath $framesFolder
        Write-Host "Saved $movie"
    }
} finally {
    if ($Smoke) { Remove-Item Env:AQUAPROBE_SMOKE -ErrorAction SilentlyContinue }
    if ($RecordDemo) { Remove-Item Env:AQUAPROBE_RECORD -ErrorAction SilentlyContinue }
    if (-not $Smoke -and -not $RecordDemo) { Remove-Item Env:AQUAPROBE_REALTIME -ErrorAction SilentlyContinue }
}
