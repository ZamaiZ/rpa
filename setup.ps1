[CmdletBinding()]
param()

$previousErrorActionPreference = $ErrorActionPreference
$previousOutputEncoding = $OutputEncoding
$previousConsoleEncoding = [Console]::OutputEncoding
$previousPythonUtf8 = $env:PYTHONUTF8
$previousPlaywrightBrowsersPath = $env:PLAYWRIGHT_BROWSERS_PATH
$previousTemp = $env:TEMP
$previousTmp = $env:TMP
$previousTempWasSet = Test-Path Env:TEMP
$previousTmpWasSet = Test-Path Env:TMP
$previousPythonUtf8WasSet = Test-Path Env:PYTHONUTF8
$previousPlaywrightBrowsersPathWasSet = Test-Path Env:PLAYWRIGHT_BROWSERS_PATH

try {
    $ErrorActionPreference = 'Stop'
    [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
    $OutputEncoding = [Console]::OutputEncoding
    $env:PYTHONUTF8 = '1'

    $projectRoot = $PSScriptRoot
    $localTemp = Join-Path $projectRoot '.tmp'
    $localBrowsers = Join-Path $projectRoot '.local\ms-playwright'
    New-Item -ItemType Directory -Path $localTemp -Force | Out-Null
    $env:TEMP = $localTemp
    $env:TMP = $localTemp
    $env:PLAYWRIGHT_BROWSERS_PATH = $localBrowsers

    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $pythonCommand) {
        throw 'Python was not found in PATH. Install Python 3.11 to 3.14 and open a new terminal.'
    }

    $versionText = & $pythonCommand.Source -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')"
    if ($LASTEXITCODE -ne 0) {
        throw 'Could not read the Python version.'
    }
    $versionParts = $versionText.Trim().Split('.') | ForEach-Object { [int]$_ }
    $supportedVersion = ($versionParts[0] -eq 3 -and $versionParts[1] -ge 11 -and $versionParts[1] -le 14)
    if (-not $supportedVersion) {
        throw "Python $versionText detected. Use Python 3.11, 3.12, 3.13 or 3.14."
    }

    $venvPath = Join-Path $projectRoot '.venv'
    $venvPython = Join-Path $venvPath 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
        if (Test-Path -LiteralPath $venvPath) {
            throw 'The .venv folder exists without its expected Python executable. Rename it manually and run setup again.'
        }
        Write-Host 'Creating the local virtual environment...'
        & $pythonCommand.Source -m venv $venvPath
        if ($LASTEXITCODE -ne 0) {
            throw 'Could not create .venv.'
        }
    }

    Write-Host 'Preparing pip inside the virtual environment...'
    & $venvPython -m ensurepip --upgrade --default-pip
    if ($LASTEXITCODE -ne 0) {
        throw 'Could not prepare pip in the virtual environment. The global Python was not changed.'
    }

    $localConfig = Join-Path $projectRoot 'config.local.json'
    if (-not (Test-Path -LiteralPath $localConfig -PathType Leaf)) {
        Copy-Item -LiteralPath (Join-Path $projectRoot 'config.example.json') -Destination $localConfig
        Write-Host 'Created local configuration in config.local.json.'
    } else {
        Write-Host 'Preserved existing local configuration.'
    }

    New-Item -ItemType Directory -Path (Join-Path $projectRoot '.local') -Force | Out-Null
    Write-Host 'Installing the pinned dependencies into .venv...'
    & $venvPython -m pip install -r (Join-Path $projectRoot 'requirements.txt')
    if ($LASTEXITCODE -ne 0) {
        throw 'Dependency installation failed. Check package-index access and run setup again.'
    }

    Write-Host 'Installing the Playwright Chromium browser into .local\ms-playwright...'
    & $venvPython -m playwright install chromium
    if ($LASTEXITCODE -ne 0) {
        throw 'Chromium installation failed. Check access to the Playwright browser download host and run setup again.'
    }

    $previousPythonPath = $env:PYTHONPATH
    $previousPythonPathWasSet = Test-Path Env:PYTHONPATH
    $env:PYTHONPATH = Join-Path $projectRoot 'src'
    try {
        Push-Location $projectRoot
        try {
            Write-Host 'Checking the installation...'
            & $venvPython -m mega_rpa --config $localConfig doctor
            if ($LASTEXITCODE -ne 0) {
                throw 'Doctor found a missing required dependency.'
            }
        } finally {
            Pop-Location
        }
    } finally {
        if ($previousPythonPathWasSet) {
            $env:PYTHONPATH = $previousPythonPath
        } else {
            Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
        }
    }

    Write-Host ''
    if (-not (Test-Path -LiteralPath (Join-Path $projectRoot '.env') -PathType Leaf)) {
        Copy-Item -LiteralPath (Join-Path $projectRoot '.env.example') -Destination (Join-Path $projectRoot '.env')
    }
    Write-Host 'Local setup complete. Fill in .env, then run: powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 orion-probe'
} finally {
    if ($previousTempWasSet) { $env:TEMP = $previousTemp } else { Remove-Item Env:TEMP -ErrorAction SilentlyContinue }
    if ($previousTmpWasSet) { $env:TMP = $previousTmp } else { Remove-Item Env:TMP -ErrorAction SilentlyContinue }
    if ($previousPythonUtf8WasSet) { $env:PYTHONUTF8 = $previousPythonUtf8 } else { Remove-Item Env:PYTHONUTF8 -ErrorAction SilentlyContinue }
    if ($previousPlaywrightBrowsersPathWasSet) { $env:PLAYWRIGHT_BROWSERS_PATH = $previousPlaywrightBrowsersPath } else { Remove-Item Env:PLAYWRIGHT_BROWSERS_PATH -ErrorAction SilentlyContinue }
    $OutputEncoding = $previousOutputEncoding
    [Console]::OutputEncoding = $previousConsoleEncoding
    $ErrorActionPreference = $previousErrorActionPreference
}
