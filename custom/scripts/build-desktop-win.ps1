<#
.SYNOPSIS
    Build (and optionally install) the ZERON 薪莫愁 Windows Desktop NSIS installer.
.DESCRIPTION
    Repeatable end-to-end Windows packaging pipeline with ZERO edits to upstream files:
      1. Builds the custom ZERON 薪莫愁 Dashboard into src/octop/dashboard/ via
         custom/dashboard/vite.config.ts (skip with -SkipDashboard).
      2. Assembles the relocatable Windows portable Python runtime including
         octop (with custom dashboard) + custom/backend (zeron-xmc-ext) and
         verifies imports, extension discovery, AGPL/pymupdf exclusion, and
         branding, then stages Octop-portable-windows-<arch>-<ver>.zip +
         portable-version.json into desktop/src/resources/portable/
         (skip with -SkipPortable).
      3. Installs desktop/src dependencies via pnpm@12.15.0, builds the custom
         Electron shell via custom/desktop/electron.vite.config.ts, and packages
         the Windows NSIS installer via custom/desktop/electron-builder.config.ts
         into custom/desktop/release/.
      4. Optionally runs silent per-user installation (/S) and verifies the
         installed binary, extracted sidecar runtime, and shortcuts (-Install).
.EXAMPLE
    .\custom\scripts\build-desktop-win.ps1
.EXAMPLE
    .\custom\scripts\build-desktop-win.ps1 -SkipInstallDeps -Install
#>
[CmdletBinding()]
param(
    [ValidateSet("amd64", "arm64")]
    [string]$Arch = "amd64",

    [string]$Version = "",
    [string]$OutputDir = "",
    [string]$ServerUrl = "",
    [string]$PbsBaseUrl = "",
    [string]$PbsTag = "20251209",
    [string]$PbsPy = "3.12.12",
    [string]$GreenUvVersion = "0.12.22",

    [switch]$LocalSidecar,
    [switch]$SkipDashboard,
    [switch]$SkipPortable,
    [switch]$SkipInstallDeps,
    [switch]$Install
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$utf8NoBom = [System.Text.UTF8Encoding]::new($false)

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $false)][string[]]$Arguments = @(),
        [Parameter(Mandatory = $false)][string]$WorkingDirectory = ""
    )
    if ($WorkingDirectory) {
        Push-Location $WorkingDirectory
    }
    try {
        & $FilePath @Arguments
        if ($LASTEXITCODE -ne 0) {
            throw "Command failed (exit $LASTEXITCODE): $FilePath $($Arguments -join ' ')"
        }
    } finally {
        if ($WorkingDirectory) {
            Pop-Location
        }
    }
}

function Invoke-TempPython {
    param(
        [Parameter(Mandatory = $true)][string]$PythonExe,
        [Parameter(Mandatory = $true)][string]$TempDir,
        [Parameter(Mandatory = $true)][string]$Prefix,
        [Parameter(Mandatory = $true)][string]$Code,
        [Parameter(Mandatory = $false)][string[]]$ScriptArgs = @()
    )
    $tmpScript = Join-Path $TempDir "$Prefix-$(Get-Random).py"
    [System.IO.File]::WriteAllText($tmpScript, $Code, $utf8NoBom)
    try {
        Invoke-Checked -FilePath $PythonExe -Arguments (@($tmpScript) + $ScriptArgs)
    } finally {
        Remove-Item -Force -LiteralPath $tmpScript -ErrorAction SilentlyContinue
    }
}

function Require-Command {
    param([Parameter(Mandatory = $true)][string]$Name)
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if (-not $cmd) {
        throw "Required command '$Name' not found on PATH."
    }
    return $cmd.Source
}

function Get-ProjectVersion {
    param([Parameter(Mandatory = $true)][string]$RepoRoot)
    $pyproject = Get-Content -LiteralPath (Join-Path $RepoRoot "pyproject.toml") -Raw -Encoding UTF8
    if ($pyproject -match '(?m)^\s*version\s*=\s*"([^"]+)"') {
        return $Matches[1].Trim()
    }
    throw "Could not read version from pyproject.toml"
}

$repoRoot = ([string](& git rev-parse --show-toplevel)).Trim()
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($repoRoot)) {
    $repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
}

if ([string]::IsNullOrWhiteSpace($Version)) {
    $Version = Get-ProjectVersion -RepoRoot $repoRoot
}
if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    $OutputDir = Join-Path $repoRoot "custom\desktop\release"
}
if ([string]::IsNullOrWhiteSpace($PbsBaseUrl)) {
    if ($env:PBS_BASE_URL) {
        $PbsBaseUrl = $env:PBS_BASE_URL.TrimEnd("/")
    } else {
        $PbsBaseUrl = "https://registry.npmmirror.com/-/binary/python-build-standalone/$PbsTag"
    }
} else {
    $PbsBaseUrl = $PbsBaseUrl.TrimEnd("/")
}

$plat = "windows-$Arch"
$builderArchFlag = if ($Arch -eq "arm64") { "--arm64" } else { "--x64" }
$triple = if ($Arch -eq "arm64") { "aarch64-pc-windows-msvc" } else { "x86_64-pc-windows-msvc" }
$stageDir = Join-Path $repoRoot "desktop\src\resources\portable"

$null = Require-Command "uv"
$null = Require-Command "node"
$null = Require-Command "npx"
$tarExe = Join-Path $env:WINDIR "System32\tar.exe"
if (-not (Test-Path -LiteralPath $tarExe)) {
    throw "Windows tar.exe not found at $tarExe"
}

$desktopMode = if ($LocalSidecar) { "local" } else { "remote" }

Write-Host "=== ZERON 薪莫愁 Windows Desktop Build ===" -ForegroundColor Cyan
Write-Host "RepoRoot  : $repoRoot"
Write-Host "Mode      : $desktopMode"
if ($ServerUrl) {
    Write-Host "ServerUrl : $ServerUrl"
}
Write-Host "Platform  : $plat ($builderArchFlag)"
Write-Host "Version   : $Version"
Write-Host "OutputDir : $OutputDir"

Push-Location $repoRoot
try {
    if ($LocalSidecar) {
        # -------------------------------------------------------------------------
        # Step 1: Custom Dashboard -> src/octop/dashboard/
        # -------------------------------------------------------------------------
        if (-not $SkipDashboard) {
        Write-Host "`n=== Step 1: Building custom ZERON 薪莫愁 Dashboard ===" -ForegroundColor Cyan
        $dashboardDir = Join-Path $repoRoot "dashboard"
        if (-not (Test-Path -LiteralPath (Join-Path $dashboardDir "node_modules"))) {
            Invoke-Checked -FilePath "npm" -Arguments @("ci") -WorkingDirectory $dashboardDir
        }
        $prevNodeEnv = $env:NODE_ENV
        $prevNodeOpts = $env:NODE_OPTIONS
        try {
            $env:NODE_ENV = "production"
            $env:NODE_OPTIONS = "--max-old-space-size=4096"
            Invoke-Checked -FilePath "npx" -Arguments @("vite", "build", "--config", "../custom/dashboard/vite.config.ts") -WorkingDirectory $dashboardDir
        } finally {
            $env:NODE_ENV = $prevNodeEnv
            $env:NODE_OPTIONS = $prevNodeOpts
        }
    } else {
        Write-Host "`n=== Step 1: Skipping Dashboard build (-SkipDashboard) ===" -ForegroundColor Yellow
    }

    $dashIndex = Join-Path $repoRoot "src\octop\dashboard\index.html"
    if (-not (Test-Path -LiteralPath $dashIndex)) {
        throw "Built custom dashboard missing at $dashIndex. Run without -SkipDashboard."
    }
    $dashHtml = Get-Content -LiteralPath $dashIndex -Raw -Encoding UTF8
    if ($dashHtml -notmatch "ZERON 薪莫愁" -or $dashHtml -match "<title>Octop</title>" -or $dashHtml -match "(?i)#e85d75") {
        throw "src/octop/dashboard/index.html failed ZERON 薪莫愁 brand verification."
    }
    $customFaviconHash = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $repoRoot "custom\dashboard\public\favico.svg")).Hash
    $builtFaviconHash = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $repoRoot "src\octop\dashboard\favico.svg")).Hash
    if ($customFaviconHash -ne $builtFaviconHash) {
        throw "src/octop/dashboard/favico.svg does not match custom/dashboard/public/favico.svg."
    }
    Write-Host "[OK] Dashboard brand verification passed." -ForegroundColor Green

    # -------------------------------------------------------------------------
    # Step 2: Portable Python Runtime + zeron-xmc-ext
    # -------------------------------------------------------------------------
    if (-not $SkipPortable) {
        Write-Host "`n=== Step 2: Assembling Windows portable Python runtime ($plat) ===" -ForegroundColor Cyan
        $portableRoot = Join-Path $repoRoot "desktop\portable"
        $cacheDir = Join-Path $portableRoot ".cache"
        $runtimeDir = Join-Path $portableRoot "runtimes\$plat"
        $wheelDir = Join-Path $portableRoot "wheels\$plat"
        $releaseDir = Join-Path $portableRoot "release"
        $stagingDir = Join-Path $releaseDir "Octop-$plat"
        $zipName = "Octop-portable-$plat-$Version.zip"
        $zipPath = Join-Path $releaseDir $zipName
        $reqFile = Join-Path $portableRoot "requirements-$plat.txt"
        $overrideFile = Join-Path $portableRoot "overrides-$plat.txt"

        New-Item -ItemType Directory -Force -Path $cacheDir, (Split-Path $runtimeDir -Parent), $wheelDir, $releaseDir | Out-Null

        # 2a. Bootstrap portable CPython (python-build-standalone)
        $runtimePy = Join-Path $runtimeDir "python.exe"
        if (-not (Test-Path -LiteralPath $runtimePy)) {
            $archiveName = "cpython-$PbsPy+$PbsTag-$triple-install_only_stripped.tar.gz"
            $archivePath = Join-Path $cacheDir $archiveName
            $archiveUrl = "$PbsBaseUrl/$archiveName"
            if (-not (Test-Path -LiteralPath $archivePath) -or (Get-Item -LiteralPath $archivePath).Length -eq 0) {
                Write-Host "Downloading $archiveUrl ..."
                $tmpArchive = "$archivePath.partial"
                Remove-Item -Force -LiteralPath $tmpArchive -ErrorAction SilentlyContinue
                Invoke-Checked -FilePath "curl.exe" -Arguments @("-fL", "--retry", "3", "--retry-delay", "2", "-o", $tmpArchive, $archiveUrl)
                Move-Item -Force -LiteralPath $tmpArchive -Destination $archivePath
            } else {
                Write-Host "Using cached PBS archive: $archivePath"
            }
            $extractTmp = Join-Path $cacheDir "extract-$(Get-Random)"
            New-Item -ItemType Directory -Force -Path $extractTmp | Out-Null
            try {
                Invoke-Checked -FilePath $tarExe -Arguments @("-xzf", $archivePath, "-C", $extractTmp)
                Remove-Item -Recurse -Force -LiteralPath $runtimeDir -ErrorAction SilentlyContinue
                if (Test-Path -LiteralPath (Join-Path $extractTmp "python")) {
                    Move-Item -LiteralPath (Join-Path $extractTmp "python") -Destination $runtimeDir
                } elseif (Test-Path -LiteralPath (Join-Path $extractTmp "install")) {
                    Move-Item -LiteralPath (Join-Path $extractTmp "install") -Destination $runtimeDir
                } else {
                    throw "Unexpected python-build-standalone layout under $extractTmp"
                }
            } finally {
                Remove-Item -Recurse -Force -LiteralPath $extractTmp -ErrorAction SilentlyContinue
            }
        }
        if (-not (Test-Path -LiteralPath $runtimePy)) {
            throw "Portable CPython missing at $runtimePy"
        }

        # 2b. Export locked requirements (--extra browser only; NO pymupdf/fitz)
        Invoke-Checked -FilePath "uv" -Arguments @(
            "export", "--project", $repoRoot, "--frozen", "--no-dev",
            "--no-emit-project", "--no-hashes", "--extra", "browser",
            "-o", $reqFile
        )
        [System.IO.File]::AppendAllText($reqFile, "`nuv==$GreenUvVersion`n", $utf8NoBom)

        $hasOverrides = $false
        if ($Arch -eq "arm64") {
            $overrideBody = @(
                "psycopg-binary ; sys_platform == 'octop-unsupported'",
                "sqlite-vec ; sys_platform == 'octop-unsupported'",
                "opencv-python ; sys_platform == 'octop-unsupported'",
                "pyclipper ; sys_platform == 'octop-unsupported'",
                "cryptography==46.0.0"
            ) -join "`n"
            [System.IO.File]::WriteAllText($overrideFile, "$overrideBody`n", $utf8NoBom)
            $hasOverrides = $true
        } else {
            Remove-Item -Force -LiteralPath $overrideFile -ErrorAction SilentlyContinue
        }

        # 2c. Build fresh octop & custom/backend (zeron-xmc-ext) wheels
        Get-ChildItem -Path $wheelDir -Filter "octop-*.whl" -ErrorAction SilentlyContinue | Remove-Item -Force
        Get-ChildItem -Path $wheelDir -Filter "zeron_xmc_ext-*.whl" -ErrorAction SilentlyContinue | Remove-Item -Force
        Invoke-Checked -FilePath "uv" -Arguments @("build", "--wheel", "--out-dir", $wheelDir, $repoRoot)
        Invoke-Checked -FilePath "uv" -Arguments @("build", "--wheel", "--out-dir", $wheelDir, (Join-Path $repoRoot "custom\backend"))

        $octopWhls = @(Get-ChildItem -Path $wheelDir -Filter "octop-*.whl" | Sort-Object Name)
        $extWhls = @(Get-ChildItem -Path $wheelDir -Filter "zeron_xmc_ext-*.whl" | Sort-Object Name)
        if ($octopWhls.Count -eq 0 -or $extWhls.Count -eq 0) {
            throw "Failed to locate built octop or zeron_xmc_ext wheel in $wheelDir"
        }
        $octopWhl = $octopWhls[-1].FullName
        $extWhl = $extWhls[-1].FullName

        # 2d. Assemble staging tree
        Remove-Item -Recurse -Force -LiteralPath $stagingDir -ErrorAction SilentlyContinue
        New-Item -ItemType Directory -Force -Path (Join-Path $stagingDir "packages") | Out-Null
        Copy-Item -Recurse -Force -LiteralPath $runtimeDir -Destination (Join-Path $stagingDir "runtime")

        $stagedPy = Join-Path $stagingDir "runtime\python.exe"
        $stagedPkgs = Join-Path $stagingDir "packages"
        $uvPipBase = @(
            "pip", "install",
            "--target", $stagedPkgs,
            "--python-platform", $triple,
            "--python-version", "3.12",
            "--python", $stagedPy,
            "--only-binary", "cryptography",
            "--only-binary", "shapely"
        )
        if ($hasOverrides) {
            $uvPipBase += @("--overrides", $overrideFile)
        }

        Invoke-Checked -FilePath "uv" -Arguments ($uvPipBase + @("-r", $reqFile))
        Invoke-Checked -FilePath "uv" -Arguments ($uvPipBase + @("--no-deps", $octopWhl))
        Invoke-Checked -FilePath "uv" -Arguments ($uvPipBase + @("--no-deps", $extWhl))

        if (-not (Test-Path -LiteralPath (Join-Path $stagedPkgs "pywin32_system32"))) {
            Invoke-Checked -FilePath "uv" -Arguments ($uvPipBase + @("pywin32"))
        }

        # Copy templates and pywin32 runtime DLLs (avoid PS 5.1 -Include wildcard quirk)
        $templatesDir = Join-Path $portableRoot "templates"
        foreach ($tpl in @("start.sh", "start.bat", "launch.py", "README.txt")) {
            Copy-Item -Force -LiteralPath (Join-Path $templatesDir $tpl) -Destination (Join-Path $stagingDir $tpl)
        }
        $pywinDlls = @(
            Get-ChildItem -LiteralPath (Join-Path $stagedPkgs "pywin32_system32") -File -ErrorAction SilentlyContinue |
                Where-Object { $_.Name -like "pywintypes*.dll" -or $_.Name -like "pythoncom*.dll" }
        )
        if ($pywinDlls.Count -eq 0) {
            throw "No pywintypes/pythoncom DLLs found under $stagedPkgs\pywin32_system32"
        }
        foreach ($dll in $pywinDlls) {
            Copy-Item -Force -LiteralPath $dll.FullName -Destination (Join-Path $stagingDir "runtime\$($dll.Name)")
        }

        # Prune bloat & write UTF-8 no-BOM VERSION.txt
        Invoke-Checked -FilePath $stagedPy -Arguments @((Join-Path $portableRoot "prune_packages.py"), $stagedPkgs)
        $versionBody = @(
            "platform=$plat",
            "python=$PbsPy",
            "pbs_tag=$PbsTag",
            "octop_version=$Version"
        ) -join "`n"
        [System.IO.File]::WriteAllText((Join-Path $stagingDir "VERSION.txt"), "$versionBody`n", $utf8NoBom)

        # 2e. Verify assembled portable runtime (via temp .py file to avoid PS 5.1 arg quote stripping)
        $prevNoUserSite = $env:PYTHONNOUSERSITE
        try {
            $env:PYTHONNOUSERSITE = "1"
            $verifyArgs = @(
                (Join-Path $portableRoot "verify_imports.py"),
                "--packages", $stagedPkgs,
                "--requirements", $reqFile
            )
            if ($hasOverrides) {
                $verifyArgs += @("--overrides", $overrideFile)
            }
            Invoke-Checked -FilePath $stagedPy -Arguments $verifyArgs

            $probeCode = @'
import hashlib, importlib.util, pathlib, site, sys

pkgs = pathlib.Path(sys.argv[1])
custom_fav = pathlib.Path(sys.argv[2])
site.addsitedir(str(pkgs))

for bad in ("fitz", "pymupdf"):
    assert importlib.util.find_spec(bad) is None, f"Prohibited AGPL module present: {bad}"

from octop.infra.extensions import load_extensions

exts = load_extensions()
names = [getattr(e, "name", "") for e in exts]
assert "zeron_xmc" in names, f"zeron_xmc extension not discovered: {names}"

dash_index = pkgs / "octop" / "dashboard" / "index.html"
assert "ZERON 薪莫愁" in dash_index.read_text(encoding="utf-8"), "Dashboard index.html missing brand"

dash_fav = pkgs / "octop" / "dashboard" / "favico.svg"
assert hashlib.sha256(dash_fav.read_bytes()).hexdigest() == hashlib.sha256(custom_fav.read_bytes()).hexdigest(), "favico.svg mismatch"

print("Portable runtime verification PASS:", names)
'@
            Invoke-TempPython -PythonExe $stagedPy -TempDir $cacheDir -Prefix "_zeron_probe" -Code $probeCode -ScriptArgs @(
                $stagedPkgs,
                (Join-Path $repoRoot "custom\dashboard\public\favico.svg")
            )
        } finally {
            $env:PYTHONNOUSERSITE = $prevNoUserSite
        }

        # 2f. Zip into Octop-portable-<plat>-<version>.zip with single top-level Octop-<plat>/
        Remove-Item -Force -LiteralPath $zipPath -ErrorAction SilentlyContinue
        Write-Host "Creating portable zip: $zipPath ..."
        $zipCode = @'
import os, pathlib, sys, zipfile

root_dir = pathlib.Path(sys.argv[1])
out_zip = pathlib.Path(sys.argv[2])
base_parent = root_dir.parent

with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    for dirpath, _dirnames, filenames in os.walk(root_dir):
        for fn in filenames:
            full = pathlib.Path(dirpath) / fn
            zf.write(full, full.relative_to(base_parent).as_posix())

print(f"Wrote {out_zip} ({out_zip.stat().st_size} bytes)")
'@
        Invoke-TempPython -PythonExe $stagedPy -TempDir $cacheDir -Prefix "_zeron_zip" -Code $zipCode -ScriptArgs @(
            $stagingDir,
            $zipPath
        )

        # 2g. Stage zip + portable-version.json for electron-builder & installer.nsh
        Remove-Item -Recurse -Force -LiteralPath $stageDir -ErrorAction SilentlyContinue
        New-Item -ItemType Directory -Force -Path $stageDir | Out-Null
        Copy-Item -Force -LiteralPath $zipPath -Destination (Join-Path $stageDir $zipName)
        $zipSha = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $stageDir $zipName)).Hash.ToLowerInvariant()
        $manifestJson = "{`"version`": `"$Version`", `"sha256`": `"$zipSha`"}"
        [System.IO.File]::WriteAllText((Join-Path $stageDir "portable-version.json"), "$manifestJson`n", $utf8NoBom)
        Write-Host "[OK] Staged portable runtime in $stageDir (sha256=$zipSha)." -ForegroundColor Green
    } else {
        Write-Host "`n=== Step 2: Skipping portable runtime assembly (-SkipPortable) ===" -ForegroundColor Yellow
        if (-not (Test-Path -LiteralPath (Join-Path $stageDir "portable-version.json"))) {
            throw "Staged portable-version.json missing under $stageDir. Run without -SkipPortable."
        }
    }
    } else {
        Write-Host "`n=== Remote enterprise client mode: skipping local dashboard & portable Python sidecar ===" -ForegroundColor Cyan
    }

    # -------------------------------------------------------------------------
    # Step 3: Build Electron Shell + Package Windows NSIS Installer
    # -------------------------------------------------------------------------
    Write-Host "`n=== Step 3: Building ZERON 薪莫愁 Electron shell & NSIS installer ===" -ForegroundColor Cyan
    $setupUiBuildScript = Join-Path $repoRoot "custom\desktop\installer\build-setup-ui.ps1"
    if (Test-Path -LiteralPath $setupUiBuildScript) {
        Invoke-Checked -FilePath "powershell.exe" -Arguments @(
            "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $setupUiBuildScript
        )
    }

    $desktopSrcDir = Join-Path $repoRoot "desktop\src"
    if (-not $SkipInstallDeps -or -not (Test-Path -LiteralPath (Join-Path $desktopSrcDir "node_modules"))) {
        Invoke-Checked -FilePath "npx" -Arguments @("--yes", "pnpm@12.15.0", "--dir", "desktop/src", "install", "--frozen-lockfile")
    }

    New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
    $savedEnv = @{
        OCTOP_VERSION            = $env:OCTOP_VERSION
        OCTOP_PLATFORM           = $env:OCTOP_PLATFORM
        ZERON_DESKTOP_MODE       = $env:ZERON_DESKTOP_MODE
        ZERON_DEFAULT_SERVER_URL = $env:ZERON_DEFAULT_SERVER_URL
        ZERON_PORTABLE_STAGE_DIR = $env:ZERON_PORTABLE_STAGE_DIR
        ZERON_DESKTOP_OUT_DIR    = $env:ZERON_DESKTOP_OUT_DIR
        CSC_LINK                 = $env:CSC_LINK
        CSC_KEY_PASSWORD         = $env:CSC_KEY_PASSWORD
        WIN_CSC_LINK             = $env:WIN_CSC_LINK
        WIN_CSC_KEY_PASSWORD     = $env:WIN_CSC_KEY_PASSWORD
    }
    try {
        $env:OCTOP_VERSION = $Version
        $env:OCTOP_PLATFORM = $plat
        $env:ZERON_DESKTOP_MODE = $desktopMode
        $env:ZERON_DEFAULT_SERVER_URL = $ServerUrl
        $env:ZERON_PORTABLE_STAGE_DIR = $stageDir
        $env:ZERON_DESKTOP_OUT_DIR = $OutputDir
        $env:CSC_LINK = ""
        $env:CSC_KEY_PASSWORD = ""
        $env:WIN_CSC_LINK = ""
        $env:WIN_CSC_KEY_PASSWORD = ""

        Invoke-Checked -FilePath "npx" -Arguments @(
            "--yes", "pnpm@12.15.0", "--dir", "desktop/src", "exec",
            "electron-vite", "build", "--config", "../../custom/desktop/electron.vite.config.ts"
        )

        Invoke-Checked -FilePath "npx" -Arguments @(
            "--yes", "pnpm@12.15.0", "--dir", "desktop/src", "exec",
            "electron-builder", "--config", "../../custom/desktop/electron-builder.config.ts",
            "--win", "nsis", $builderArchFlag, "--publish", "never"
        )
    } finally {
        foreach ($kv in $savedEnv.GetEnumerator()) {
            if ($null -eq $kv.Value) {
                Remove-Item -Path "Env:$($kv.Key)" -ErrorAction SilentlyContinue
            } else {
                Set-Item -Path "Env:$($kv.Key)" -Value $kv.Value
            }
        }
    }

    $installerExe = Join-Path $OutputDir "ZERON-XinMoChou-desktop-$plat-$Version.exe"
    if (-not (Test-Path -LiteralPath $installerExe)) {
        $found = Get-ChildItem -Path $OutputDir -Filter "ZERON-XinMoChou-desktop-*.exe" -File | Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if (-not $found) {
            throw "Expected NSIS installer .exe not found under $OutputDir"
        }
        $installerExe = $found.FullName
    }
    $sizeMb = [math]::Round((Get-Item -LiteralPath $installerExe).Length / 1MB, 2)
    Write-Host "`n[PASS] Built NSIS installer: $installerExe ($sizeMb MB)" -ForegroundColor Green

    # -------------------------------------------------------------------------
    # Step 4: Optional Silent Per-User Install (-Install)
    # -------------------------------------------------------------------------
    if ($Install) {
        Write-Host "`n=== Step 4: Silently installing ZERON 薪莫愁 (/S) ===" -ForegroundColor Cyan
        $proc = Start-Process -FilePath $installerExe -ArgumentList "/S" -Wait -PassThru
        if ($proc.ExitCode -ne 0) {
            throw "NSIS silent install failed with exit code $($proc.ExitCode)."
        }

        $regInstallDir = (Get-ItemProperty -Path "HKCU:\Software\17866bd5-16f7-57ea-956d-f7b9012ee417" -Name "InstallLocation" -ErrorAction SilentlyContinue).InstallLocation
        $installDir = if (-not [string]::IsNullOrWhiteSpace($regInstallDir)) {
            $regInstallDir
        } else {
            Join-Path $env:LOCALAPPDATA "Programs\zeron-xinmouchou"
        }
        $installedExe = Join-Path $installDir "ZERON 薪莫愁.exe"
        $desktopLink = Join-Path ([Environment]::GetFolderPath("Desktop")) "ZERON 薪莫愁.lnk"
        $startMenuLink = Join-Path ([Environment]::GetFolderPath("Programs")) "ZERON 薪莫愁.lnk"

        $expectedPaths = @($installedExe, $desktopLink, $startMenuLink)
        if ($LocalSidecar) {
            $sidecarPy = Join-Path $installDir "resources\sidecar\runtime\python.exe"
            $sidecarLaunch = Join-Path $installDir "resources\sidecar\launch.py"
            $expectedPaths += @($sidecarPy, $sidecarLaunch)
        }
        foreach ($p in $expectedPaths) {
            if (-not (Test-Path -LiteralPath $p)) {
                throw "Post-install verification failed: missing $p"
            }
        }
        Write-Host "[PASS] Installed app : $installedExe" -ForegroundColor Green
        Write-Host "[PASS] Desktop link  : $desktopLink" -ForegroundColor Green
        Write-Host "[PASS] Start Menu    : $startMenuLink" -ForegroundColor Green
    }
} finally {
    Pop-Location
}
