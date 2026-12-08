<#
.SYNOPSIS
    Compile ZeronSetupUI.exe (DirectX/WPF PerMonitorV2 Modern Installer & Uninstaller UI)
    and generate branded NSIS fallback bitmaps into custom/desktop/.cache/installer/.
.DESCRIPTION
    Uses built-in Windows .NET Framework 4.x csc.exe + System.Drawing — requires zero
    external SDKs, zero NuGet downloads, and zero binary files checked into Git.
#>
[CmdletBinding()]
param(
    [string]$OutDir = "",
    [string]$ScreenshotTestDir = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$installerSrcDir = $PSScriptRoot
$customDesktopDir = Split-Path -Parent $installerSrcDir
if ([string]::IsNullOrWhiteSpace($OutDir)) {
    $OutDir = Join-Path $customDesktopDir ".cache\installer"
}
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$csPath = Join-Path $installerSrcDir "ZeronSetupUI.cs"
$manifestPath = Join-Path $installerSrcDir "ZeronSetupUI.manifest"
$iconIcoPath = Join-Path $customDesktopDir "resources\icon.ico"
$iconPngPath = Join-Path $customDesktopDir "resources\icon.png"

foreach ($req in @($csPath, $manifestPath, $iconIcoPath, $iconPngPath)) {
    if (-not (Test-Path -LiteralPath $req)) {
        throw "Required installer source asset missing: $req"
    }
}

# Locate built-in .NET Framework 4.x csc.exe + WPF assemblies
$fwDir = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319"
if (-not (Test-Path -LiteralPath (Join-Path $fwDir "csc.exe"))) {
    $fwDir = "C:\Windows\Microsoft.NET\Framework\v4.0.30319"
}
$cscExe = Join-Path $fwDir "csc.exe"
$wpfDir = Join-Path $fwDir "WPF"
if (-not (Test-Path -LiteralPath $cscExe)) {
    throw ".NET Framework 4.x csc.exe not found under C:\Windows\Microsoft.NET."
}

Add-Type -AssemblyName System.Drawing

function Save-Uncompressed24BitBmp {
    param(
        [Parameter(Mandatory = $true)][System.Drawing.Bitmap]$Source,
        [Parameter(Mandatory = $true)][string]$Destination
    )
    $bmp24 = New-Object System.Drawing.Bitmap($Source.Width, $Source.Height, [System.Drawing.Imaging.PixelFormat]::Format24bppRgb)
    try {
        $g = [System.Drawing.Graphics]::FromImage($bmp24)
        try {
            $g.DrawImage($Source, 0, 0, $Source.Width, $Source.Height)
        } finally {
            $g.Dispose()
        }
        $bmp24.Save($Destination, [System.Drawing.Imaging.ImageFormat]::Bmp)
    } finally {
        $bmp24.Dispose()
    }
}

# 1. Create optimized 192x192 embedded brand PNG for crisp HiDPI rendering
$brandResPng = Join-Path $OutDir "brand-192.png"
$srcImg = [System.Drawing.Image]::FromFile($iconPngPath)
try {
    $resized = New-Object System.Drawing.Bitmap(192, 192, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    try {
        $g = [System.Drawing.Graphics]::FromImage($resized)
        try {
            $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
            $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
            $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
            $g.Clear([System.Drawing.Color]::Transparent)
            $g.DrawImage($srcImg, 0, 0, 192, 192)
        } finally {
            $g.Dispose()
        }
        $resized.Save($brandResPng, [System.Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $resized.Dispose()
    }

    # 2. Generate branded NSIS fallback installerSidebar.bmp (164x314, 24-bit BMP)
    $sidebarBmpPath = Join-Path $OutDir "installerSidebar.bmp"
    $sb = New-Object System.Drawing.Bitmap(164, 314, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    try {
        $g = [System.Drawing.Graphics]::FromImage($sb)
        try {
            $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
            $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
            $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::ClearTypeGridFit

            $rect = New-Object System.Drawing.Rectangle(0, 0, 164, 314)
            $bgBrush = New-Object System.Drawing.Drawing2D.LinearGradientBrush(
                $rect,
                [System.Drawing.Color]::FromArgb(255, 13, 22, 42),
                [System.Drawing.Color]::FromArgb(255, 19, 53, 118),
                90.0
            )
            $g.FillRectangle($bgBrush, $rect)
            $bgBrush.Dispose()

            # Soft sapphire & gold decorative circles
            $orbBlue = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(46, 56, 149, 255))
            $g.FillEllipse($orbBlue, -40, -30, 180, 180)
            $orbBlue.Dispose()

            $orbGold = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(34, 251, 191, 36))
            $g.FillEllipse($orbGold, 70, 210, 130, 130)
            $orbGold.Dispose()

            $g.DrawImage($srcImg, 46, 58, 72, 72)

            $fontTitle = New-Object System.Drawing.Font("Microsoft YaHei UI", 12, [System.Drawing.FontStyle]::Bold)
            $fontSub = New-Object System.Drawing.Font("Microsoft YaHei UI", 8, [System.Drawing.FontStyle]::Regular)
            $whiteBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(248, 250, 252))
            $mutedBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(178, 203, 242))
            $sf = New-Object System.Drawing.StringFormat
            $sf.Alignment = [System.Drawing.StringAlignment]::Center

            $g.DrawString("ZERON 薪莫愁", $fontTitle, $whiteBrush, [System.Drawing.RectangleF]::new(6, 144, 152, 26), $sf)
            $g.DrawString("企业智能协同桌面端", $fontSub, $mutedBrush, [System.Drawing.RectangleF]::new(6, 172, 152, 22), $sf)

            $sf.Dispose()
            $mutedBrush.Dispose()
            $whiteBrush.Dispose()
            $fontSub.Dispose()
            $fontTitle.Dispose()
        } finally {
            $g.Dispose()
        }
        Save-Uncompressed24BitBmp -Source $sb -Destination $sidebarBmpPath
    } finally {
        $sb.Dispose()
    }

    # 3. Generate branded NSIS fallback installerHeader.bmp (150x57, 24-bit BMP)
    $headerBmpPath = Join-Path $OutDir "installerHeader.bmp"
    $hb = New-Object System.Drawing.Bitmap(150, 57, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    try {
        $g = [System.Drawing.Graphics]::FromImage($hb)
        try {
            $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
            $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
            $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::ClearTypeGridFit
            $g.Clear([System.Drawing.Color]::White)

            $g.DrawImage($srcImg, 104, 10, 36, 36)
        } finally {
            $g.Dispose()
        }
        Save-Uncompressed24BitBmp -Source $hb -Destination $headerBmpPath
    } finally {
        $hb.Dispose()
    }
} finally {
    $srcImg.Dispose()
}

# 4. Compile ZeronSetupUI.exe
$outExe = Join-Path $OutDir "ZeronSetupUI.exe"
$cscArgs = @(
    "/nologo",
    "/target:winexe",
    "/optimize+",
    "/platform:anycpu",
    "/utf8output",
    "/out:$outExe",
    "/win32icon:$iconIcoPath",
    "/win32manifest:$manifestPath",
    "/resource:$brandResPng,zeron.brand.png",
    "/reference:$(Join-Path $wpfDir 'PresentationFramework.dll')",
    "/reference:$(Join-Path $wpfDir 'PresentationCore.dll')",
    "/reference:$(Join-Path $wpfDir 'WindowsBase.dll')",
    "/reference:$(Join-Path $fwDir 'System.Xaml.dll')",
    "/reference:$(Join-Path $fwDir 'System.dll')",
    "/reference:$(Join-Path $fwDir 'System.Core.dll')",
    $csPath
)

& $cscExe @cscArgs
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $outExe)) {
    throw "Failed to compile ZeronSetupUI.exe (csc exit code $LASTEXITCODE)."
}

$exeKb = [math]::Round((Get-Item -LiteralPath $outExe).Length / 1KB, 1)
Write-Host "[OK] Compiled ZeronSetupUI.exe ($exeKb KB) + NSIS brand bitmaps in $OutDir" -ForegroundColor Green

if (-not [string]::IsNullOrWhiteSpace($ScreenshotTestDir)) {
    $proc = Start-Process -FilePath $outExe -ArgumentList @(
        "--self-test-screenshots", $ScreenshotTestDir,
        "--version", "1.0.3b8",
        "--estimated-kb", "388000"
    ) -Wait -PassThru
    if ($proc.ExitCode -ne 0) {
        throw "ZeronSetupUI --self-test-screenshots failed with exit code $($proc.ExitCode)."
    }
    Write-Host "[OK] Rendered HiDPI UI verification screenshots in $ScreenshotTestDir" -ForegroundColor Green
}
