<#
.SYNOPSIS
    Deploy ZERON 薪莫愁 server stack from local workspace to a Linux host (/opt/zeron-xmc).
.DESCRIPTION
    Zero-secret repeatable deployment script:
      1. Packages tracked repo sources + local custom/ changes into a clean tar.gz
         (excludes .venv, node_modules, build caches, desktop releases, and secrets).
      2. Uploads the archive to <RemoteBaseDir>/src and syncs production Compose,
         server ops scripts (LF normalized, chmod +x), and OPS_RUNBOOK.md.
      3. Runs <RemoteBaseDir>/scripts/deploy.sh to build a tagged image, roll out
         PostgreSQL + ZERON 薪莫愁 app, and verify health + setup lockdown.
      4. Optionally triggers local Windows Enterprise Desktop Client packaging
         pointed at the deployed server (-BuildDesktop).
.EXAMPLE
    .\custom\scripts\deploy-server.ps1 -ServerHost 10.0.1.9 -User dusong -Port 8098
.EXAMPLE
    .\custom\scripts\deploy-server.ps1 -ServerHost 10.0.1.9 -User dusong -Port 8098 -BuildDesktop
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ServerHost,

    [string]$User = "dusong",
    [int]$SshPort = 22,
    [string]$IdentityFile = (Join-Path $env:USERPROFILE ".ssh\id_ed25519_zeron_ops"),
    [string]$RemoteBaseDir = "/opt/zeron-xmc",
    [int]$Port = 8098,
    [string]$Scheme = "http",
    [string]$DesktopServerUrl = "",
    [switch]$SkipRemoteBuild,
    [switch]$BuildDesktop,
    [switch]$InstallDesktop
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $false)][string[]]$Arguments = @()
    )
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed (exit $LASTEXITCODE): $FilePath $($Arguments -join ' ')"
    }
}

function Invoke-RemoteBash {
    param(
        [Parameter(Mandatory = $true)][string[]]$SshBaseArgs,
        [Parameter(Mandatory = $true)][string]$Target,
        [Parameter(Mandatory = $true)][string]$Script
    )
    $normalized = $Script -replace "`r`n", "`n"
    $b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($normalized))
    Invoke-Checked -FilePath "ssh" -Arguments ($SshBaseArgs + @($Target, "echo $b64 | base64 -d | bash"))
}

$repoRoot = ([string](& git rev-parse --show-toplevel)).Trim()
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($repoRoot)) {
    throw "Must run inside the git repository."
}
$gitRev = ([string](& git rev-parse --short HEAD)).Trim()
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$releaseId = "$stamp-$gitRev"

$sshBase = @("-p", "$SshPort", "-o", "StrictHostKeyChecking=accept-new")
$scpBase = @("-P", "$SshPort", "-o", "StrictHostKeyChecking=accept-new")
if ($IdentityFile -and (Test-Path -LiteralPath $IdentityFile)) {
    $sshBase += @("-i", $IdentityFile, "-o", "BatchMode=yes")
    $scpBase += @("-i", $IdentityFile, "-o", "BatchMode=yes")
}
$target = "$User@$ServerHost"

Write-Host "=== ZERON 薪莫愁 Server Deployment ===" -ForegroundColor Cyan
Write-Host "Target    : $target ($RemoteBaseDir)"
Write-Host "Release   : $releaseId"
Write-Host "Endpoint  : ${Scheme}://${ServerHost}:${Port}"

Push-Location $repoRoot
$tmpTar = Join-Path ([System.IO.Path]::GetTempPath()) "zeron-xmc-src-$releaseId.tar.gz"
try {
    # 1. Build clean source bundle (tracked files + untracked custom/ files, no build junk or secrets)
    Write-Host "`n[1/4] Packing clean source archive..." -ForegroundColor Cyan
    $packScript = @'
import os, pathlib, subprocess, sys, tarfile

repo = pathlib.Path(sys.argv[1]).resolve()
out_tar = pathlib.Path(sys.argv[2]).resolve()

tracked = subprocess.check_output(
    ["git", "ls-files", "-z"], cwd=repo
).split(b"\x00")
untracked_custom = subprocess.check_output(
    ["git", "ls-files", "--others", "--exclude-standard", "-z", "--", "custom"], cwd=repo
).split(b"\x00")

exclude_prefixes = (
    "src/octop/dashboard/",
    "desktop/portable/",
    "desktop/src/out/",
    "desktop/src/resources/portable/",
    "custom/desktop/release/",
    "custom/desktop/.cache/",
    "tests/",
)

paths = []
seen = set()
for raw in tracked + untracked_custom:
    if not raw:
        continue
    rel = raw.decode("utf-8")
    if rel in seen:
        continue
    if any(rel.startswith(p) for p in exclude_prefixes):
        continue
    if rel.endswith((".env", ".key", ".pem")):
        continue
    full = repo / rel
    if full.is_file():
        seen.add(rel)
        paths.append((rel, full))

paths.sort(key=lambda item: item[0])
with tarfile.open(out_tar, "w:gz", compresslevel=6) as tf:
    for rel, full in paths:
        info = tf.gettarinfo(str(full), arcname=rel)
        # Normalize Windows CRLF on shell scripts inside the archive.
        if rel.endswith(".sh"):
            data = full.read_bytes().replace(b"\r\n", b"\n")
            info.size = len(data)
            info.mode = 0o755
            import io
            tf.addfile(info, io.BytesIO(data))
        else:
            with full.open("rb") as fh:
                tf.addfile(info, fh)

print(f"Packed {len(paths)} files -> {out_tar} ({out_tar.stat().st_size / (1024*1024):.2f} MB)")
'@
    $pyHelper = Join-Path ([System.IO.Path]::GetTempPath()) "zeron-pack-$releaseId.py"
    [System.IO.File]::WriteAllText($pyHelper, $packScript, [System.Text.UTF8Encoding]::new($false))
    try {
        Invoke-Checked -FilePath "uv" -Arguments @("run", "--no-sync", "python", $pyHelper, $repoRoot, $tmpTar)
    } finally {
        Remove-Item -Force -LiteralPath $pyHelper -ErrorAction SilentlyContinue
    }

    # 2. Ensure remote layout and upload source tarball
    Write-Host "`n[2/4] Uploading source bundle to $target..." -ForegroundColor Cyan
    $prepCmd = "set -euo pipefail`nmkdir -p '$RemoteBaseDir/src' '$RemoteBaseDir/compose' '$RemoteBaseDir/config' '$RemoteBaseDir/data/pg' '$RemoteBaseDir/data/octop' '$RemoteBaseDir/backups' '$RemoteBaseDir/logs' '$RemoteBaseDir/scripts'"
    Invoke-RemoteBash -SshBaseArgs $sshBase -Target $target -Script $prepCmd

    $remoteTar = "$RemoteBaseDir/logs/src-$releaseId.tar.gz"
    Invoke-Checked -FilePath "scp" -Arguments ($scpBase + @($tmpTar, "${target}:${remoteTar}"))

    # 3. Extract atomically and sync ops scripts + compose + runbook
    Write-Host "`n[3/4] Syncing source, compose, and ops scripts on server..." -ForegroundColor Cyan
    $syncCmd = @"
set -euo pipefail
rm -rf '$RemoteBaseDir/src.next'
mkdir -p '$RemoteBaseDir/src.next'
tar -xzf '$remoteTar' -C '$RemoteBaseDir/src.next'
rm -f '$remoteTar'
rm -rf '$RemoteBaseDir/src.prev'
if [ -d '$RemoteBaseDir/src' ]; then mv '$RemoteBaseDir/src' '$RemoteBaseDir/src.prev'; fi
mv '$RemoteBaseDir/src.next' '$RemoteBaseDir/src'
rm -rf '$RemoteBaseDir/src.prev'
cp -f '$RemoteBaseDir/src/custom/deploy/docker-compose.server.yml' '$RemoteBaseDir/compose/docker-compose.prod.yml'
cp -f '$RemoteBaseDir/src/custom/deploy/OPS_RUNBOOK.md' '$RemoteBaseDir/OPS_RUNBOOK.md'
cp -f '$RemoteBaseDir/src/custom/deploy/server.env.example' '$RemoteBaseDir/config/.env.example'
cp -f '$RemoteBaseDir/src/custom/deploy/server-scripts/'*.sh '$RemoteBaseDir/scripts/'
chmod 755 '$RemoteBaseDir/scripts/'*.sh
"@
    Invoke-RemoteBash -SshBaseArgs $sshBase -Target $target -Script $syncCmd

    # 4. Run remote deploy & health verification
    if (-not $SkipRemoteBuild) {
        Write-Host "`n[4/4] Building & rolling out containers on $ServerHost..." -ForegroundColor Cyan
        Invoke-RemoteBash -SshBaseArgs $sshBase -Target $target -Script "set -euo pipefail`nbash '$RemoteBaseDir/scripts/deploy.sh' '$releaseId'"
    } else {
        Write-Host "`n[4/4] Skipping remote build (-SkipRemoteBuild)." -ForegroundColor Yellow
    }

    if ($BuildDesktop -or $InstallDesktop) {
        $serverUrl = if (-not [string]::IsNullOrWhiteSpace($DesktopServerUrl)) {
            $DesktopServerUrl.TrimEnd("/")
        } else {
            "${Scheme}://${ServerHost}:${Port}"
        }
        Write-Host "`n=== Building local Windows Enterprise Desktop Client -> $serverUrl ===" -ForegroundColor Cyan
        $desktopParams = @{ ServerUrl = $serverUrl }
        if ($InstallDesktop) {
            $desktopParams["Install"] = $true
        }
        & (Join-Path $repoRoot "custom\scripts\build-desktop-win.ps1") @desktopParams
        if ($LASTEXITCODE -ne 0) {
            throw "Desktop client build failed (exit $LASTEXITCODE)"
        }
    }

    Write-Host "`n[PASS] ZERON 薪莫愁 server deployment complete: ${Scheme}://${ServerHost}:${Port}" -ForegroundColor Green
} finally {
    Remove-Item -Force -LiteralPath $tmpTar -ErrorAction SilentlyContinue
    Pop-Location
}
