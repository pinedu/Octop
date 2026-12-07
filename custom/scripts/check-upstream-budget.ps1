<#
.SYNOPSIS
    Verify ZERON 薪莫愁 upstream touch budget locally.
.DESCRIPTION
    Checks branch commits (vs BaseRef), staged changes, unstaged changes, and
    untracked non-ignored files to ensure ZERO upstream files outside `custom/`,
    `.github/workflows/fork-*`, and `custom/patches/upstream-touch-allowlist.txt`
    have been modified. Also prints cumulative upstream drift vs `origin/main`.
.EXAMPLE
    .\custom\scripts\check-upstream-budget.ps1
.EXAMPLE
    .\custom\scripts\check-upstream-budget.ps1 -BaseRef origin/main
#>
[CmdletBinding()]
param(
    [string]$BaseRef = "",
    [string]$AllowlistPath = "custom/patches/upstream-touch-allowlist.txt"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Invoke-Git {
    param([string[]]$GitArgs)
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $out = & git -c core.quotepath=false -c core.safecrlf=false @GitArgs 2>&1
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
        if ($null -ne $line -and -not ($line -is [System.Management.Automation.ErrorRecord])) {
            $s = $line.ToString().Trim()
            if ($s -ne "") {
                $s
            }
        }
    }
}

function Test-GitRef {
    param([string]$RefName)
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & git rev-parse --verify --quiet $RefName *> $null
        return ($LASTEXITCODE -eq 0)
    } finally {
        $ErrorActionPreference = $prevEap
    }
}

$repoRoot = @(Invoke-Git @("rev-parse", "--show-toplevel"))[0]
Push-Location $repoRoot
try {
    if ([string]::IsNullOrWhiteSpace($BaseRef)) {
        if (Test-GitRef "origin/custom/main") {
            $BaseRef = "origin/custom/main"
        } elseif (Test-GitRef "origin/main") {
            $BaseRef = "origin/main"
        } elseif (Test-GitRef "main") {
            $BaseRef = "main"
        } else {
            $BaseRef = "HEAD"
        }
    } elseif (-not (Test-GitRef $BaseRef)) {
        throw "BaseRef '$BaseRef' does not exist in this repository."
    }

    # Load allowlist (strip comments, blank lines, and normalize slashes)
    $allowlist = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::Ordinal)
    $fullAllowlistPath = Join-Path $repoRoot $AllowlistPath
    if (Test-Path -LiteralPath $fullAllowlistPath) {
        foreach ($rawLine in Get-Content -LiteralPath $fullAllowlistPath -Encoding UTF8) {
            $line = $rawLine.Trim().Replace("\", "/")
            if ($line -eq "" -or $line.StartsWith("#")) {
                continue
            }
            [void]$allowlist.Add($line)
        }
    }

    # Collect all touched files across branch diff, index, working tree, and untracked
    $touched = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::Ordinal)
    $allFiles = New-Object 'System.Collections.Generic.List[string]'
    foreach ($f in @(Invoke-Git @("diff", "--name-only", "$BaseRef...HEAD"))) { $allFiles.Add($f) }
    foreach ($f in @(Invoke-Git @("diff", "--cached", "--name-only"))) { $allFiles.Add($f) }
    foreach ($f in @(Invoke-Git @("diff", "--name-only"))) { $allFiles.Add($f) }
    foreach ($f in @(Invoke-Git @("ls-files", "--others", "--exclude-standard"))) { $allFiles.Add($f) }
    foreach ($item in $allFiles) {
        $norm = $item.Replace("\", "/")
        if ($norm -ne "") {
            [void]$touched.Add($norm)
        }
    }

    $violations = New-Object 'System.Collections.Generic.List[string]'
    $allowedHooks = New-Object 'System.Collections.Generic.List[string]'
    $customFiles = New-Object 'System.Collections.Generic.List[string]'

    foreach ($file in ($touched | Sort-Object)) {
        if ($file -match '^(custom/|\.github/workflows/fork-)') {
            $customFiles.Add($file)
        } elseif ($allowlist.Contains($file)) {
            $allowedHooks.Add($file)
        } else {
            $violations.Add($file)
        }
    }

    Write-Host "=== ZERON 薪莫愁 Upstream Touch Budget Check ===" -ForegroundColor Cyan
    Write-Host "Repository : $repoRoot"
    Write-Host "BaseRef    : $BaseRef"
    Write-Host "Allowlist  : $AllowlistPath ($($allowlist.Count) approved path(s))"
    Write-Host "Custom/Fork files touched : $($customFiles.Count)"

    if ($allowedHooks.Count -gt 0) {
        Write-Host "`n[Allowed upstream hooks]" -ForegroundColor Yellow
        foreach ($h in $allowedHooks) {
            Write-Host "  + $h" -ForegroundColor Yellow
        }
    }

    # Informational cumulative drift vs origin/main
    if (Test-GitRef "origin/main") {
        $mergeBase = @(Invoke-Git @("merge-base", "origin/main", "HEAD"))[0]
        $drift = @(@(Invoke-Git @("diff", "--name-only", $mergeBase, "HEAD")) |
            ForEach-Object { $_.Replace("\", "/") } |
            Where-Object { $_ -notmatch '^(custom/|\.github/workflows/fork-)' })
        Write-Host "`n[Cumulative upstream drift vs origin/main ($($mergeBase.Substring(0, 8)))]" -ForegroundColor DarkCyan
        if ($drift.Count -eq 0) {
            Write-Host "  <none — 0-diff upstream>" -ForegroundColor Green
        } else {
            foreach ($d in $drift) {
                Write-Host "  ~ $d" -ForegroundColor Yellow
            }
        }
    }

    if ($violations.Count -gt 0) {
        Write-Host "`n[FAIL] Unauthorized edits to upstream files detected ($($violations.Count)):" -ForegroundColor Red
        foreach ($v in $violations) {
            Write-Host "  x $v" -ForegroundColor Red
        }
        Write-Host "`nMove changes into custom/, add an approved entry to $AllowlistPath, or use a sync/* branch for upstream updates." -ForegroundColor Red
        exit 1
    }

    Write-Host "`n[PASS] Upstream touch budget clean (0 unauthorized upstream edits)." -ForegroundColor Green
    exit 0
} finally {
    Pop-Location
}
