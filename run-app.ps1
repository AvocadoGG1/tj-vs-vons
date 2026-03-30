param(
    [switch]$TraderJoesProfile,
    [ValidateSet("chrome", "edge")]
    [string]$Browser = "chrome",
    [string]$ProfileDir = "Default",
    [int]$ManualWaitSeconds = 15
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvDir = Join-Path $ProjectRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$RequirementsPath = Join-Path $ProjectRoot "requirements.txt"
$AppPath = Join-Path $ProjectRoot "app.py"

function Invoke-Python {
    param(
        [Parameter(ValueFromRemainingArguments = $true)]
        [string[]]$Args
    )

    & $VenvPython @Args
    if ($LASTEXITCODE -ne 0) {
        throw "Python command failed: $VenvPython $($Args -join ' ')"
    }
}

function Require-Command([string]$Name) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required command '$Name' was not found on PATH."
    }
}

function Ensure-Venv {
    if (Test-Path $VenvPython) {
        return
    }

    Require-Command "python"
    Write-Host "Creating virtual environment..."
    Push-Location $ProjectRoot
    try {
        & python -m venv .venv
    }
    finally {
        Pop-Location
    }

    if (-not (Test-Path $VenvPython)) {
        throw "Failed to create .venv. Install a working Python first, then rerun this script."
    }
}

function Ensure-Pip {
    try {
        Invoke-Python -m pip --version | Out-Null
    }
    catch {
        Write-Host "Bootstrapping pip..."
        Invoke-Python -m ensurepip --upgrade
    }
}

function Ensure-PythonPackages {
    try {
        Invoke-Python -c "import flask, requests, bs4, selenium, playwright" | Out-Null
    }
    catch {
        Write-Host "Installing Python dependencies..."
        Invoke-Python -m pip install --upgrade pip
        Invoke-Python -m pip install -r $RequirementsPath
    }
}

function Ensure-PlaywrightChromium {
    $PlaywrightCache = Join-Path $env:LOCALAPPDATA "ms-playwright"
    $HasChromium = Test-Path (Join-Path $PlaywrightCache "chromium-*")
    if (-not $HasChromium) {
        Write-Host "Installing Playwright Chromium..."
        Invoke-Python -m playwright install chromium
    }
}

function Set-TjProfileEnv {
    if (-not $TraderJoesProfile) {
        return
    }

    $env:TJ_USE_SELENIUM_PROFILE = "1"
    $env:TJ_BROWSER = $Browser
    if ($Browser -eq "edge") {
        $env:TJ_USER_DATA_DIR = Join-Path $env:LOCALAPPDATA "Microsoft\Edge\User Data"
    }
    else {
        $env:TJ_USER_DATA_DIR = Join-Path $env:LOCALAPPDATA "Google\Chrome\User Data"
    }
    $env:TJ_PROFILE_DIR = $ProfileDir
    $env:TJ_MANUAL_WAIT_SECONDS = $ManualWaitSeconds.ToString()

    Write-Host "Trader Joe's profile mode enabled for $Browser ($ProfileDir)."
}

Ensure-Venv
Ensure-Pip
Ensure-PythonPackages
Ensure-PlaywrightChromium
$env:TJ_AUTO_SELENIUM_PROFILE = "1"
Set-TjProfileEnv

Write-Host "Starting app at http://127.0.0.1:5000"
Invoke-Python $AppPath
