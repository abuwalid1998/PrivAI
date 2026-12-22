<#
Installs what PrivAI Guard needs, downloads the project and prepares it. Windows 10 and 11.

  irm https://raw.githubusercontent.com/abuwalid1998/PrivAI/main/install.ps1 -OutFile install.ps1
  powershell -ExecutionPolicy Bypass -File install.ps1

Options: -Dir <folder>  -Start  -Check  -NoOcr
Safe to run again: it updates the project and keeps your data.
#>
param([string]$Dir = "", [switch]$Start, [switch]$Check, [switch]$NoOcr)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # the progress bar makes downloads very slow
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$Repo = "https://github.com/abuwalid1998/PrivAI.git"
if ($env:PRIVAI_REPO) { $Repo = $env:PRIVAI_REPO }
$Branch = "main"
if ($env:PRIVAI_BRANCH) { $Branch = $env:PRIVAI_BRANCH }

function Say($t) { Write-Host ""; Write-Host $t -ForegroundColor Cyan }
function Test-Tool($n) { [bool](Get-Command $n -ErrorAction SilentlyContinue) }
function Assert-Ok($what) { if ($LASTEXITCODE -ne 0) { throw "$what did not work. The messages above say why." } }

function Get-Checked($Url, $Out, $Sha256) {
    Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $Out
    if ((Get-FileHash -Algorithm SHA256 -Path $Out).Hash -ne $Sha256) {
        Remove-Item $Out
        throw "The download $Url does not match its checksum. Nothing was installed from it."
    }
}

function Get-Text($Url) {
    $f = [IO.Path]::GetTempFileName()
    try { Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $f; return [IO.File]::ReadAllText($f) } finally { Remove-Item $f }
}

function Update-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User") + ";" + $env:Path
}

function Install-Winget($Id, $Name) {
    if (-not (Test-Tool "winget")) { return $false }
    Say "Installing $Name"
    winget install --id $Id --exact --source winget --silent --accept-package-agreements --accept-source-agreements | Out-Host
    Update-Path
    return ($LASTEXITCODE -eq 0)
}

function Get-Project {
    # Run from inside a copy of the project: prepare that copy as it is
    if (-not $Dir -and $PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot "privai.py"))) { return $PSScriptRoot }
    if (-not $Dir) { $script:Dir = Join-Path (Get-Location).Path "PrivAI" }
    if (-not (Test-Tool "git")) {
        [void](Install-Winget "Git.Git" "Git")
        if (-not (Test-Tool "git")) { throw "Git is needed. Install it from https://git-scm.com, open a new window and run this again." }
    }
    if ((Test-Path (Join-Path $Dir ".git")) -and (Test-Path (Join-Path $Dir "privai.py"))) {
        Say "Updating the project in $Dir"
        git -C $Dir pull --ff-only | Out-Host
        Assert-Ok "The update"
    } elseif ((Test-Path $Dir) -and (Get-ChildItem -Force $Dir | Select-Object -First 1)) {
        throw "$Dir already exists and is not PrivAI. Choose another folder with -Dir."
    } else {
        Say "Downloading the project to $Dir"
        git clone --branch $Branch $Repo $Dir | Out-Host
        Assert-Ok "The download"
    }
    return (Resolve-Path $Dir).Path
}

function Get-Uv($Tools) {
    $zip = Join-Path $Tools "uv.zip"
    $url = "https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip"
    Get-Checked $url $zip ((Get-Text "$url.sha256").Trim() -split "\s+")[0]
    Expand-Archive -Force -Path $zip -DestinationPath (Join-Path $Tools "uv")
    Remove-Item $zip
    return (Join-Path (Join-Path $Tools "uv") "uv.exe")
}

function Find-Python {   # an installed 64-bit Python 3.11 to 3.13 that can create virtual environments
    $ErrorActionPreference = "Continue"   # Windows PowerShell treats error output of a program as a failure
    $ask = "import sys, venv, ensurepip; print(sys.executable if (3, 11) <= sys.version_info[:2] <= (3, 13) and sys.maxsize > 2**32 else '')"
    foreach ($c in @("py", "-3.12"), @("py", "-3.13"), @("py", "-3.11"), @("python"), @("python3")) {
        if (-not (Test-Tool $c[0])) { continue }
        $options = @($c | Select-Object -Skip 1)
        try { $found = & $c[0] @options -c $ask 2>$null | Select-Object -Last 1 } catch { continue }
        if ($LASTEXITCODE -eq 0 -and $found) { return $found }
    }
}

function Get-Python($Root) {
    $venv = Join-Path $Root ".venv\Scripts\python.exe"
    if (Test-Path $venv) { return $venv }
    $found = Find-Python
    if ($found) { return $found }
    Say "Getting a private copy of Python 3.12 (an existing Python stays as it is)"
    $tools = Join-Path $Root ".tools"
    $uv = Get-Uv $tools
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $tools "python"
    & $uv python install --no-bin --no-registry 3.12 | Out-Host
    Assert-Ok "The Python download"
    $py = & $uv python find --managed-python 3.12
    Assert-Ok "Finding Python"
    return $py
}

function Test-Node {
    if (-not (Test-Tool "node") -or -not (Test-Tool "npm")) { return $false }
    $v = [version]((node --version).TrimStart("v"))
    return ($v -ge [version]"22.12.0") -or ($v.Major -eq 20 -and $v -ge [version]"20.19.0")
}

function Get-Node($Root) {
    $dest = Join-Path $Root ".tools\node"
    if ((Test-Node) -or (Test-Path (Join-Path $dest "node.exe"))) { return }
    Say "Getting a private copy of Node.js 22, to build the interface"
    $base = "https://nodejs.org/dist/latest-v22.x"
    $line = (Get-Text "$base/SHASUMS256.txt") -split "`n" | Where-Object { $_ -match "node-v[\d.]+-win-x64\.zip\s*$" } | Select-Object -First 1
    $sum, $file = $line.Trim() -split "\s+"
    $zip = Join-Path $Root ".tools\node.zip"
    $tmp = Join-Path $Root ".tools\node-unpack"
    Get-Checked "$base/$file" $zip $sum
    Expand-Archive -Force -Path $zip -DestinationPath $tmp
    Move-Item (Join-Path $tmp ($file -replace "\.zip$", "")) $dest
    Remove-Item -Recurse $zip, $tmp
}

function Get-Ocr($Root) {
    $exe = Join-Path $env:ProgramFiles "Tesseract-OCR\tesseract.exe"
    if (-not (Test-Tool "tesseract") -and -not (Test-Path $exe)) { [void](Install-Winget "UB-Mannheim.TesseractOCR" "Tesseract, to read scanned images") }
    if (-not (Test-Tool "tesseract") -and -not (Test-Path $exe)) {
        Write-Warning "Tesseract could not be installed. Everything works except reading scanned images."
        return
    }
    $data = Join-Path $Root ".tools\tessdata"
    New-Item -ItemType Directory -Force $data | Out-Null
    $langs = @{ eng = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"; ara = "e3206d3dc87fd50c24a0fb9f01838615911d25168f4e64415244b67d2bb3e729" }
    foreach ($l in $langs.Keys) {
        $f = Join-Path $data "$l.traineddata"
        if (-not (Test-Path $f)) { Get-Checked "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/$l.traineddata" $f $langs[$l] }
    }
}

function Install-PrivAI {
    if (-not [Environment]::Is64BitOperatingSystem) { throw "A 64-bit Windows is needed." }
    $root = Get-Project
    New-Item -ItemType Directory -Force (Join-Path $root ".tools") | Out-Null
    if (-not $NoOcr) { Get-Ocr $root }
    $py = Get-Python $root
    Get-Node $root
    Say "Preparing PrivAI. The first time takes a few minutes."
    $main = Join-Path $root "privai.py"
    & $py $main --prepare
    Assert-Ok "The preparation"
    if ($Check) { & $py $main --check; Assert-Ok "The test run" }
    $venv = Join-Path $root ".venv\Scripts\python.exe"
    Say "PrivAI is ready"
    if ($Start) { & $venv $main; return }
    Write-Host "Start it with:"
    Write-Host ""
    Write-Host "  & `"$venv`" `"$main`""
    Write-Host ""
    if (-not (Test-Tool "ollama")) { Write-Host "For AI-written reports, also install Ollama (https://ollama.com). The built-in analyst works without it." }
}

# Dot-sourcing loads the functions without installing anything
if ($MyInvocation.InvocationName -ne ".") { Install-PrivAI }
