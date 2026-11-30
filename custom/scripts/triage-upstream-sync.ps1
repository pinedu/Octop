<#
.SYNOPSIS
    Read-only pre-flight triage before syncing a TencentCloud/Octop release tag.
.DESCRIPTION
    Fetches the requested upstream tag into isolated `refs/upstream-tags/<tag>`
    (never polluting `refs/tags/*`), prints first-parent commits since merge-base,
    CHANGELOG.md delta, DB migrations / dependency / extension-seam diffs, and
    overlapping files modified by both fork and upstream.
.EXAMPLE
    .\custom\scripts\triage-upstream-sync.ps1 -TargetTag v1.0.3b9
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$TargetTag,

    [string]$UpstreamRemote = "upstream",
    [string]$BaseBranch = "origin/custom/main"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Invoke-GitLines {
    param([string[]]$GitArgs)
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $out = & git -c core.quotepath=false @GitArgs 2>&1
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevEap
    }
    if ($code -ne 0) {
        throw "git $($GitArgs -join ' ') failed (exit $code): $($out -join [Environment]::NewLine)"
    }
    if ($null -eq $out) {
        return
    }
    foreach ($line in @($out)) {
        if ($null -ne $line) {
            $line.ToString()
        }
    }
}

$repoRoot = @(Invoke-GitLines @("rev-parse", "--show-toplevel"))[0].Trim()
Push-Location $repoRoot
try {
    # Verify upstream remote exists
    $remotes = @(Invoke-GitLines @("remote") | ForEach-Object { $_.Trim() })
    if ($remotes -notcontains $UpstreamRemote) {
        throw "Git remote '$UpstreamRemote' is not configured. Add it with: git remote add upstream https://github.com/TencentCloud/Octop.git"
    }

    $tagRef = "refs/upstream-tags/$TargetTag"
    Write-Host "=== Fetching upstream tag '$TargetTag' into isolated '$tagRef' ===" -ForegroundColor Cyan
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & git fetch --no-tags $UpstreamRemote "refs/tags/${TargetTag}:${tagRef}"
        $fetchCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevEap
    }
    if ($fetchCode -ne 0) {
        throw "Failed to fetch tag '$TargetTag' from remote '$UpstreamRemote'. Verify the tag exists on TencentCloud/Octop."
    }

    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & git rev-parse --verify --quiet $BaseBranch *> $null
        $baseExists = ($LASTEXITCODE -eq 0)
    } finally {
        $ErrorActionPreference = $prevEap
    }
    if (-not $baseExists) {
        Write-Warning "BaseBranch '$BaseBranch' not found locally; falling back to HEAD."
        $BaseBranch = "HEAD"
    }

    $lastSync = @(Invoke-GitLines @("merge-base", $BaseBranch, $tagRef))[0].Trim()
    $commitCount = @(Invoke-GitLines @("rev-list", "--count", "$lastSync..$tagRef"))[0].Trim()

    Write-Host "`n=== 1. Sync Summary ===" -ForegroundColor Cyan
    Write-Host "Fork base      : $BaseBranch"
    Write-Host "Target tag     : $TargetTag ($tagRef)"
    Write-Host "Merge base     : $lastSync"
    Write-Host "Commits ahead  : $commitCount"

    Write-Host "`n=== 2. First-Parent Commits Since Merge Base ===" -ForegroundColor Cyan
    $logLines = @(Invoke-GitLines @("log", "--first-parent", "--oneline", "$lastSync..$tagRef"))
    if ($logLines.Count -eq 0) {
        Write-Host "  (Already up to date with $TargetTag)" -ForegroundColor Green
    } else {
        $logLines | ForEach-Object { Write-Host "  $_" }
    }

    Write-Host "`n=== 3. Upstream CHANGELOG.md Diff ===" -ForegroundColor Cyan
    $changelogDiff = @(Invoke-GitLines @("diff", "$lastSync..$tagRef", "--", "CHANGELOG.md"))
    if ($changelogDiff.Count -eq 0) {
        Write-Host "  (No CHANGELOG.md changes)"
    } else {
        $changelogDiff | Select-Object -First 120 | ForEach-Object { Write-Host $_ }
        if ($changelogDiff.Count -gt 120) {
            Write-Host "  ... ($($changelogDiff.Count - 120) more lines; run 'git diff $lastSync..$tagRef -- CHANGELOG.md' to view all)" -ForegroundColor DarkGray
        }
    }

    Write-Host "`n=== 4. DB Migrations, Dependencies & Extension Seams Delta ===" -ForegroundColor Cyan
    $watchPaths = @(
        "src/octop/infra/db/migrations/",
        "pyproject.toml",
        "dashboard/package.json",
        "desktop/src/package.json",
        "src/octop/infra/extensions.py",
        "src/octop/api/app.py",
        "src/octop/config.py"
    )
    $statArgs = @("diff", "--stat", "$lastSync..$tagRef", "--") + $watchPaths
    $statLines = @(Invoke-GitLines $statArgs)
    if ($statLines.Count -eq 0) {
        Write-Host "  (No changes in watched migrations, manifests, or extension seams)" -ForegroundColor Green
    } else {
        $statLines | ForEach-Object { Write-Host "  $_" }
    }

    Write-Host "`n=== 5. Conflict-Overlap Preview (Fork vs Upstream) ===" -ForegroundColor Cyan
    $forkChanged = @(@(Invoke-GitLines @("diff", "--name-only", "$lastSync..$BaseBranch")) |
        ForEach-Object { $_.Trim().Replace("\", "/") } |
        Where-Object { $_ -ne "" -and $_ -notmatch '^(custom/|\.github/workflows/fork-)' })
    $upChanged = @(@(Invoke-GitLines @("diff", "--name-only", "$lastSync..$tagRef")) |
        ForEach-Object { $_.Trim().Replace("\", "/") } |
        Where-Object { $_ -ne "" })

    $upSet = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::Ordinal)
    foreach ($u in $upChanged) { [void]$upSet.Add($u) }

    $overlap = @($forkChanged | Where-Object { $upSet.Contains($_) } | Sort-Object -Unique)
    if ($overlap.Count -gt 0) {
        Write-Warning "OVERLAPPING FILES ($($overlap.Count)) — manual merge review required:"
        foreach ($o in $overlap) {
            Write-Host "  ! $o" -ForegroundColor Yellow
        }
    } else {
        Write-Host "  ZERO OVERLAP! Clean --no-ff merge expected." -ForegroundColor Green
    }

    Write-Host "`n=== Next Step (Playbook A) ===" -ForegroundColor Cyan
    Write-Host "  .\custom\scripts\sync-upstream-tag.ps1 -TargetTag $TargetTag" -ForegroundColor White
    exit 0
} finally {
    Pop-Location
}
