<#
.SYNOPSIS
    Playbook B: Selectively cherry-pick a single merged upstream PR into custom/main.
.DESCRIPTION
    Inspects a merged PR on `TencentCloud/Octop` via `gh`, determines whether its
    merge commit has 1 parent (squash merge) or 2+ parents (merge commit), creates
    `sync/cherry-pick-pr-<N>` (or `sync/partial-pr-<N>` when `-ExcludePaths` is
    specified), and applies the commit with full upstream provenance (`-x` or
    `Upstream-Commit:` trailer) compatible with `.github/workflows/fork-ci.yml`.
.EXAMPLE
    .\custom\scripts\cherry-pick-upstream-pr.ps1 -PrNumber 3217
.EXAMPLE
    .\custom\scripts\cherry-pick-upstream-pr.ps1 -PrNumber 3217 -ExcludePaths @("CHANGELOG.md", "docs/")
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [int]$PrNumber,

    [string[]]$ExcludePaths = @(),
    [string]$UpstreamRepo = "TencentCloud/Octop",
    [string]$ForkRepo = "pinedu/Octop",
    [string]$UpstreamRemote = "upstream",
    [string]$OriginRemote = "origin",
    [switch]$CreatePr
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Invoke-GitQuiet {
    param([string[]]$GitArgs)
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & git @GitArgs *> $null
        return $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevEap
    }
}

$repoRoot = ([string](& git rev-parse --show-toplevel)).Trim()
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($repoRoot)) {
    throw "Not inside a Git repository."
}

Push-Location $repoRoot
try {
    # 1. Require clean working tree
    $status = @(& git status --porcelain)
    if ($status.Count -gt 0) {
        Write-Host "Working tree is not clean. Commit or stash changes first:" -ForegroundColor Red
        $status | ForEach-Object { Write-Host "  $_" -ForegroundColor Yellow }
        exit 1
    }

    # 2. Query upstream PR metadata via gh
    Write-Host "=== Step 1: Inspecting $UpstreamRepo#$PrNumber ===" -ForegroundColor Cyan
    $prJson = @(& gh pr view $PrNumber --repo $UpstreamRepo --json title,state,mergedAt,mergeCommit,files) -join [Environment]::NewLine
    if ($LASTEXITCODE -ne 0) {
        throw "gh pr view $PrNumber --repo $UpstreamRepo failed."
    }
    $meta = $prJson | ConvertFrom-Json
    if ($meta.state -ne "MERGED" -or $null -eq $meta.mergeCommit -or [string]::IsNullOrWhiteSpace($meta.mergeCommit.oid)) {
        throw "PR #$PrNumber is not merged (state=$($meta.state)). For unmerged PRs, test via: git fetch $UpstreamRemote pull/$PrNumber/head:upstream-pr-$PrNumber"
    }

    $sha = [string]$meta.mergeCommit.oid
    $prTitle = [string]$meta.title
    $prFiles = @($meta.files)
    Write-Host "Title     : $prTitle"
    Write-Host "Merged At : $($meta.mergedAt)"
    Write-Host "Commit SHA: $sha"
    Write-Host "Files ($($prFiles.Count)):"
    foreach ($f in $prFiles) {
        Write-Host "  - $($f.path)"
    }

    # 3. Inspect parent count via GitHub API
    $commitJson = @(& gh api "repos/$UpstreamRepo/commits/$sha") -join [Environment]::NewLine
    if ($LASTEXITCODE -ne 0) {
        throw "gh api repos/$UpstreamRepo/commits/$sha failed."
    }
    $commitObj = $commitJson | ConvertFrom-Json
    $parentCount = @($commitObj.parents).Count
    Write-Host "Parents   : $parentCount"

    # 4. Fetch origin/custom/main and upstream commit (without polluting refs/tags/*)
    Write-Host "`n=== Step 2: Fetching $OriginRemote and $UpstreamRemote commit ===" -ForegroundColor Cyan
    & git fetch $OriginRemote
    if ($LASTEXITCODE -ne 0) { throw "git fetch $OriginRemote failed." }

    & git fetch --no-tags $UpstreamRemote develop
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Fetching upstream develop failed; attempting direct commit fetch..."
    }
    if ((Invoke-GitQuiet @("cat-file", "-e", "$sha^{commit}")) -ne 0) {
        & git fetch --no-tags $UpstreamRemote $sha
        if ($LASTEXITCODE -ne 0) {
            & git fetch --no-tags $UpstreamRemote main
            if ($LASTEXITCODE -ne 0) {
                throw "Could not fetch commit $sha from $UpstreamRemote."
            }
        }
    }

    # 5. Create branch from origin/custom/main
    $isPartial = ($ExcludePaths.Count -gt 0)
    $branchName = if ($isPartial) { "sync/partial-pr-$PrNumber" } else { "sync/cherry-pick-pr-$PrNumber" }
    Write-Host "=== Step 3: Checking out '$branchName' from $OriginRemote/custom/main ===" -ForegroundColor Cyan
    & git checkout -B $branchName "$OriginRemote/custom/main"
    if ($LASTEXITCODE -ne 0) { throw "git checkout -B $branchName failed." }

    # 6. Apply cherry-pick
    $prevSkip = $env:SKIP_PRECOMMIT
    $env:SKIP_PRECOMMIT = "1"
    $cpExit = 0
    try {
        if (-not $isPartial) {
            if ($parentCount -le 1) {
                Write-Host "=== Step 4: Running git cherry-pick -x $sha ===" -ForegroundColor Cyan
                & git cherry-pick -x $sha
            } else {
                Write-Host "=== Step 4: Running git cherry-pick -x -m 1 $sha (multi-parent merge commit) ===" -ForegroundColor Cyan
                & git cherry-pick -x -m 1 $sha
            }
            $cpExit = $LASTEXITCODE
        } else {
            if ($parentCount -le 1) {
                Write-Host "=== Step 4: Running partial git cherry-pick -n $sha (excluding: $($ExcludePaths -join ', ')) ===" -ForegroundColor Cyan
                & git cherry-pick -n $sha
            } else {
                Write-Host "=== Step 4: Running partial git cherry-pick -n -m 1 $sha (excluding: $($ExcludePaths -join ', ')) ===" -ForegroundColor Cyan
                & git cherry-pick -n -m 1 $sha
            }
            $cpExit = $LASTEXITCODE

            if ($cpExit -eq 0) {
                foreach ($exPath in $ExcludePaths) {
                    $normEx = $exPath.Trim().Replace("\", "/")
                    if ($normEx -eq "") { continue }
                    Write-Host "  Excluding path: $normEx" -ForegroundColor Yellow
                    # Restore to HEAD if path exists in HEAD; otherwise unstage & remove newly added path
                    if ((Invoke-GitQuiet @("cat-file", "-e", "HEAD:$normEx")) -eq 0) {
                        [void](Invoke-GitQuiet @("reset", "HEAD", "--", $normEx))
                        [void](Invoke-GitQuiet @("checkout", "HEAD", "--", $normEx))
                    } else {
                        [void](Invoke-GitQuiet @("rm", "-rf", "--cached", "--ignore-unmatch", "--", $normEx))
                        $fsTarget = Join-Path $repoRoot $normEx
                        if (Test-Path -LiteralPath $fsTarget) {
                            Remove-Item -LiteralPath $fsTarget -Recurse -Force
                        }
                    }
                }

                $staged = @(& git diff --cached --name-only)
                if ($staged.Count -eq 0) {
                    throw "Nothing left staged after excluding paths ($($ExcludePaths -join ', '))."
                }

                $exclSummary = $ExcludePaths -join ", "
                & git commit `
                    -m "chore(upstream): backport $UpstreamRepo#$PrNumber ($prTitle)" `
                    -m "Upstream-Commit: $sha (excluded: $exclSummary)"
                if ($LASTEXITCODE -ne 0) { throw "git commit failed." }
            }
        }
    } finally {
        if ($null -eq $prevSkip) {
            Remove-Item Env:SKIP_PRECOMMIT -ErrorAction SilentlyContinue
        } else {
            $env:SKIP_PRECOMMIT = $prevSkip
        }
    }

    if ($cpExit -ne 0) {
        Write-Host "`n[CONFLICT] Cherry-pick stopped with conflicts:" -ForegroundColor Red
        $conflicted = @(& git -c core.quotepath=false diff --name-only --diff-filter=U)
        foreach ($f in $conflicted) {
            Write-Host "  ! $f" -ForegroundColor Yellow
        }
        Write-Host "`nResolve conflicts, then continue:" -ForegroundColor Cyan
        if ($isPartial) {
            Write-Host "  Exclude unwanted paths, stage fixes, and commit with trailer: Upstream-Commit: $sha"
        } else {
            Write-Host '  git add <resolved-files>; $env:SKIP_PRECOMMIT = "1"; git cherry-pick --continue; Remove-Item Env:SKIP_PRECOMMIT'
        }
        Write-Host "Or abort with: git cherry-pick --abort" -ForegroundColor DarkGray
        exit 1
    }

    Write-Host "`n[SUCCESS] Cherry-picked $UpstreamRepo#$PrNumber onto '$branchName'!" -ForegroundColor Green

    $outPrTitle = "chore(upstream): cherry-pick $UpstreamRepo#$PrNumber ($prTitle)"
    $outPrBody = @"
Selective backport of $UpstreamRepo#$PrNumber (commit ``$sha``).

- Parent count: $parentCount
- Excluded paths: $(if ($isPartial) { $ExcludePaths -join ', ' } else { '<none>' })
- Provenance verified for ``.github/workflows/fork-ci.yml`` (``sync-provenance`` job).
"@

    if ($CreatePr) {
        Write-Host "`n=== Step 5: Pushing '$branchName' & Opening PR into custom/main ===" -ForegroundColor Cyan
        & git push -u $OriginRemote $branchName
        if ($LASTEXITCODE -ne 0) { throw "git push failed." }
        & gh pr create --repo $ForkRepo --base custom/main --head $branchName --title $outPrTitle --body $outPrBody
        if ($LASTEXITCODE -ne 0) { throw "gh pr create failed." }
    } else {
        Write-Host "`n=== Next Steps ===" -ForegroundColor Cyan
        Write-Host "  1. Run verification tests (uv run --no-sync pytest custom/backend/tests -v)"
        Write-Host "  2. Push & open PR into custom/main:"
        Write-Host "       git push -u $OriginRemote $branchName"
        Write-Host "       gh pr create --repo $ForkRepo --base custom/main --head $branchName --title `"$outPrTitle`""
    }

    exit 0
} finally {
    Pop-Location
}
