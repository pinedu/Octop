<#
.SYNOPSIS
    Playbook A: Merge a vetted TencentCloud/Octop release tag into an ephemeral sync branch.
.DESCRIPTION
    1. Syncs the fork's pure upstream mirror branch `main` via `gh repo sync`.
    2. Fetches the target upstream tag into isolated `refs/upstream-tags/<tag>`.
    3. Creates/resets `sync/upstream-<tag>` from `origin/custom/main`.
    4. Merges with `SKIP_PRECOMMIT=1 git merge --no-ff` (preserving 3-way ancestry).
    5. Reports conflict summary or verification/PR instructions (always `--merge`, NEVER `--squash`).
.EXAMPLE
    .\custom\scripts\sync-upstream-tag.ps1 -TargetTag v1.0.3b9
.EXAMPLE
    .\custom\scripts\sync-upstream-tag.ps1 -TargetTag v1.0.3 -CreatePr
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$TargetTag,

    [string]$ForkRepo = "pinedu/Octop",
    [string]$UpstreamRemote = "upstream",
    [string]$OriginRemote = "origin",
    [switch]$SkipRepoSync,
    [switch]$CreatePr
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repoRoot = ([string](& git rev-parse --show-toplevel)).Trim()
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($repoRoot)) {
    throw "Not inside a Git repository."
}

Push-Location $repoRoot
try {
    # 1. Require a clean working tree
    $status = @(& git status --porcelain)
    if ($status.Count -gt 0) {
        Write-Host "Working tree is not clean. Commit or stash changes before syncing:" -ForegroundColor Red
        $status | ForEach-Object { Write-Host "  $_" -ForegroundColor Yellow }
        exit 1
    }

    # 2. Fast-forward pure mirror `main` on GitHub first (so fork-ci origin/main check stays current)
    if (-not $SkipRepoSync) {
        Write-Host "=== Step 1: Syncing mirror branch 'main' on $ForkRepo ===" -ForegroundColor Cyan
        & gh repo sync $ForkRepo -b main
        if ($LASTEXITCODE -ne 0) {
            throw "gh repo sync $ForkRepo -b main failed (exit $LASTEXITCODE)."
        }
    } else {
        Write-Host "=== Step 1: Skipping 'gh repo sync' (-SkipRepoSync) ===" -ForegroundColor Yellow
    }

    # 3. Fetch origin & isolated upstream tag
    Write-Host "=== Step 2: Fetching $OriginRemote and isolated upstream tag '$TargetTag' ===" -ForegroundColor Cyan
    & git fetch $OriginRemote
    if ($LASTEXITCODE -ne 0) { throw "git fetch $OriginRemote failed." }

    $tagRef = "refs/upstream-tags/$TargetTag"
    & git fetch --no-tags $UpstreamRemote "refs/tags/${TargetTag}:${tagRef}"
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to fetch tag '$TargetTag' from '$UpstreamRemote'."
    }

    $lastSync = ([string](& git merge-base "$OriginRemote/custom/main" $tagRef)).Trim()
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($lastSync)) {
        throw "Unable to compute merge-base between $OriginRemote/custom/main and $tagRef."
    }

    # 4. Checkout ephemeral sync branch from origin/custom/main
    $syncBranch = "sync/upstream-$TargetTag"
    Write-Host "=== Step 3: Checking out '$syncBranch' from $OriginRemote/custom/main ===" -ForegroundColor Cyan
    & git checkout -B $syncBranch "$OriginRemote/custom/main"
    if ($LASTEXITCODE -ne 0) { throw "git checkout -B $syncBranch failed." }

    # 5. Merge with --no-ff and SKIP_PRECOMMIT=1
    Write-Host "=== Step 4: Merging $tagRef with --no-ff (SKIP_PRECOMMIT=1) ===" -ForegroundColor Cyan
    $prevSkip = $env:SKIP_PRECOMMIT
    $env:SKIP_PRECOMMIT = "1"
    $mergeExit = 0
    try {
        & git merge --no-ff $tagRef -m "chore(sync): merge upstream $TargetTag into custom/main"
        $mergeExit = $LASTEXITCODE
    } finally {
        if ($null -eq $prevSkip) {
            Remove-Item Env:SKIP_PRECOMMIT -ErrorAction SilentlyContinue
        } else {
            $env:SKIP_PRECOMMIT = $prevSkip
        }
    }

    if ($mergeExit -ne 0) {
        Write-Host "`n[CONFLICT] Merge stopped with conflicts. Resolve carefully before committing:" -ForegroundColor Red
        $conflicted = @(& git -c core.quotepath=false diff --name-only --diff-filter=U)
        foreach ($f in $conflicted) {
            Write-Host "  ! $f" -ForegroundColor Yellow
        }
        Write-Host "`nLockfile recovery hints (if conflicted — NEVER use merge=ours):" -ForegroundColor Cyan
        Write-Host "  uv.lock                   : resolve pyproject.toml -> git checkout --theirs uv.lock -> uv lock -> git add uv.lock"
        Write-Host "  dashboard/package-lock.json: resolve dashboard/package.json -> git checkout --theirs dashboard/package-lock.json -> (cd dashboard; npm install --package-lock-only) -> git add dashboard/package-lock.json"
        Write-Host "`nAfter resolving all conflicts, complete the merge commit with:" -ForegroundColor Cyan
        Write-Host '  $env:SKIP_PRECOMMIT = "1"; git commit --no-edit; Remove-Item Env:SKIP_PRECOMMIT'
        Write-Host "Or abort with: git merge --abort" -ForegroundColor DarkGray
        exit 1
    }

    Write-Host "`n[SUCCESS] Clean --no-ff merge completed on branch '$syncBranch'!" -ForegroundColor Green
    Write-Host "`n=== Step 5: Mandatory Local Verification Checklist ===" -ForegroundColor Cyan
    Write-Host "  1. Sync Python env (inexact!) & reinstall custom extension:"
    Write-Host "       uv sync --inexact"
    Write-Host "       uv pip install -e ./custom/backend"
    Write-Host "  2. Run backend & upstream compatibility tests (--no-sync!):"
    Write-Host "       uv run --no-sync ruff check custom/backend custom/plugins"
    Write-Host "       uv run --no-sync pytest custom/backend/tests -v"
    Write-Host "       uv run --no-sync pytest tests/unit/infra/test_extensions.py tests/unit/db/test_db_pool.py -q"
    Write-Host "  3. Verify AGPL pymupdf/fitz is NOT installed:"
    Write-Host '       uv run --no-sync python -c "import importlib.util; assert importlib.util.find_spec(''fitz'') is None"'
    Write-Host "  4. Typecheck & build custom dashboard:"
    Write-Host "       Push-Location dashboard; npm ci; npx tsc -p ../custom/dashboard/tsconfig.json --noEmit; `$env:NODE_OPTIONS='--max-old-space-size=4096'; npx vite build --config ../custom/dashboard/vite.config.ts; Pop-Location"

    $prTitle = "chore(sync): upgrade upstream base to $TargetTag"
    $prBody = @"
Upgrades upstream TencentCloud/Octop base from ``$($lastSync.Substring(0, 8))`` to ``$TargetTag``.

- Merge branch: ``$syncBranch`` (``--no-ff``)
- **CRITICAL MERGE RULE**: Merge this PR using **Merge commit** (``gh pr merge --merge --delete-branch``). **NEVER squash** — squashing breaks Git 3-way merge-base ancestry and causes future upstream syncs to re-conflict!
"@

    if ($CreatePr) {
        Write-Host "`n=== Step 6: Pushing '$syncBranch' & Opening PR into custom/main ===" -ForegroundColor Cyan
        & git push -u $OriginRemote $syncBranch
        if ($LASTEXITCODE -ne 0) { throw "git push failed." }
        & gh pr create --repo $ForkRepo --base custom/main --head $syncBranch --title $prTitle --body $prBody
        if ($LASTEXITCODE -ne 0) { throw "gh pr create failed." }
        Write-Host "`n[REMINDER] When CI is green, merge with: gh pr merge --merge --delete-branch (NEVER --squash!)" -ForegroundColor Yellow
    } else {
        Write-Host "`n=== Step 6: Push & Open PR (after tests pass) ===" -ForegroundColor Cyan
        Write-Host "  git push -u $OriginRemote $syncBranch"
        Write-Host "  gh pr create --repo $ForkRepo --base custom/main --head $syncBranch --title `"$prTitle`" --body `"Upgrades upstream base to $TargetTag. Merge with --merge (DO NOT squash).`""
        Write-Host "  gh pr merge --merge --delete-branch   # CRITICAL: NEVER use --squash!" -ForegroundColor Yellow
    }

    exit 0
} finally {
    Pop-Location
}
