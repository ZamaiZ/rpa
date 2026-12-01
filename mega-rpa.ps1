[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$CliArguments
)

$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Run setup.ps1 before using the Mega RPA CLI.'
}

$previousConsoleEncoding = [Console]::OutputEncoding
$previousPythonUtf8 = $env:PYTHONUTF8
$previousPythonPath = $env:PYTHONPATH
$previousPlaywrightBrowsersPath = $env:PLAYWRIGHT_BROWSERS_PATH
$previousPlaywrightBrowsersPathWasSet = Test-Path Env:PLAYWRIGHT_BROWSERS_PATH
$nativeErrorPreferenceExists = Test-Path Variable:PSNativeCommandUseErrorActionPreference
$previousNativeErrorPreference = $null
if ($nativeErrorPreferenceExists) {
    $previousNativeErrorPreference = $PSNativeCommandUseErrorActionPreference
    $PSNativeCommandUseErrorActionPreference = $false
}
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = Join-Path $projectRoot 'src'
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $projectRoot '.local\ms-playwright'
$exitCode = 0
try {
    Push-Location $projectRoot
    try {
        & $python -m mega_rpa @CliArguments
        $exitCode = $LASTEXITCODE
    } finally {
        Pop-Location
    }
} finally {
    [Console]::OutputEncoding = $previousConsoleEncoding
    if ($null -eq $previousPythonUtf8) {
        Remove-Item Env:PYTHONUTF8 -ErrorAction SilentlyContinue
    } else {
        $env:PYTHONUTF8 = $previousPythonUtf8
    }
    if ($null -eq $previousPythonPath) {
        Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
    } else {
        $env:PYTHONPATH = $previousPythonPath
    }
    if ($previousPlaywrightBrowsersPathWasSet) {
        $env:PLAYWRIGHT_BROWSERS_PATH = $previousPlaywrightBrowsersPath
    } else {
        Remove-Item Env:PLAYWRIGHT_BROWSERS_PATH -ErrorAction SilentlyContinue
    }
    if ($nativeErrorPreferenceExists) {
        $PSNativeCommandUseErrorActionPreference = $previousNativeErrorPreference
    }
}
exit $exitCode
