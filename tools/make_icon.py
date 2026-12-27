"""Generate crisp multi-resolution KanaRoll B-3 Open-Arc Vocaloid icon (PNG + Windows ICO).

Uses built-in Windows WPF vector rendering (PresentationCore) + HighQualityBicubic downsampling
from a 1024px supersampled master to produce razor-sharp transparent multi-frame ICO/PNG assets
with zero external Python dependencies.
"""

from __future__ import annotations

import os
import struct
import subprocess
import tempfile
from pathlib import Path

SIZES = (16, 24, 32, 48, 64, 128, 256)

_WPF_RENDER_PS1 = r"""
param([Parameter(Mandatory=$true)][string]$OutDir)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName PresentationCore, WindowsBase, System.Drawing

function New-SolidBrush([string]$hex) {
    $c = [System.Windows.Media.ColorConverter]::ConvertFromString($hex)
    $b = New-Object System.Windows.Media.SolidColorBrush($c)
    $b.Freeze()
    return $b
}

function New-Pen([string]$hex, [double]$width) {
    $p = New-Object System.Windows.Media.Pen((New-SolidBrush $hex), $width)
    $p.StartLineCap = [System.Windows.Media.PenLineCap]::Round
    $p.EndLineCap   = [System.Windows.Media.PenLineCap]::Round
    $p.LineJoin     = [System.Windows.Media.PenLineJoin]::Round
    $p.Freeze()
    return $p
}

function Geom([string]$d) {
    $g = [System.Windows.Media.Geometry]::Parse($d)
    $g.Freeze()
    return $g
}

function Combine-Geoms([System.Windows.Media.Geometry]$a, [System.Windows.Media.Geometry]$b, [System.Windows.Media.GeometryCombineMode]$mode) {
    $cg = New-Object System.Windows.Media.CombinedGeometry($mode, $a, $b)
    $cg.Freeze()
    return $cg
}

function RoundedRectGeom([double]$x, [double]$y, [double]$w, [double]$h, [double]$r, [double]$angle = 0) {
    $rect = New-Object System.Windows.Rect($x, $y, $w, $h)
    $rg = New-Object System.Windows.Media.RectangleGeometry($rect, $r, $r)
    if ($angle -ne 0) {
        $rg.Transform = New-Object System.Windows.Media.RotateTransform($angle, ($x + $w / 2.0), ($y + $h / 2.0))
    }
    $rg.Freeze()
    return $rg
}

function CircleGeom([double]$cx, [double]$cy, [double]$r) {
    $eg = New-Object System.Windows.Media.EllipseGeometry((New-Object System.Windows.Point($cx, $cy)), $r, $r)
    $eg.Freeze()
    return $eg
}

# Master B-3 Open-Arc Graphic Badge geometry (1024x1024 coordinate space)
$pTwinTailLeftOuter = Geom "M 362,250 C 312,218 248,246 212,312 C 154,418 124,548 152,654 C 182,764 286,826 398,858 C 450,872 478,898 478,934 C 522,884 526,808 478,746 C 428,680 342,646 286,568 C 242,504 246,410 296,334 C 318,300 344,284 366,274 Z"
$pTwinTailCutout    = Geom "M 276,304 C 216,392 182,520 216,624 C 250,726 346,774 446,818 C 374,764 290,708 256,616 C 222,526 242,412 292,322 Z"
$pLeftTailClean     = Combine-Geoms $pTwinTailLeftOuter $pTwinTailCutout ([System.Windows.Media.GeometryCombineMode]::Exclude)

$pCrownAndBangs = Geom "M 368,236 C 424,186 520,174 606,204 C 676,228 724,296 724,384 C 724,414 714,442 702,462 C 706,422 706,374 690,330 C 694,378 678,426 636,456 C 652,410 652,356 636,308 C 624,358 600,398 568,424 C 584,382 590,336 582,298 C 562,348 548,408 544,462 C 542,494 550,518 558,536 C 534,514 516,482 508,442 C 504,492 514,544 532,598 C 494,568 476,522 472,466 C 454,484 426,530 400,564 C 392,532 372,508 352,466 C 322,404 316,328 346,268 Z"
$pTwinTailRight = Geom "M 718,292 C 796,336 854,394 850,466 C 848,504 828,538 798,562 C 810,518 814,474 798,428 C 782,384 748,350 716,326 Z"
$pFaceProfile   = Geom "M 636,318 C 658,366 664,412 660,444 C 668,464 686,484 694,494 C 696,498 692,504 684,508 C 674,513 672,516 674,524 C 676,530 668,534 668,538 C 672,544 670,552 660,558 C 656,574 648,596 628,604 C 606,612 580,602 560,602 C 540,602 528,626 526,658 C 524,686 534,710 554,728 C 514,722 480,694 468,650 C 456,606 460,554 474,496 L 488,434 L 544,334 Z"

$pHeadbandOuter = Geom "M 594,198 C 544,174 484,198 454,264 C 440,294 432,334 428,370 L 474,376 C 480,334 490,296 508,266 C 530,228 564,212 598,214 Z"
$pHeadbandMoat  = Geom "M 606,188 C 546,158 472,188 440,258 C 424,292 416,334 412,378 L 488,386 C 494,340 504,302 522,274 C 544,238 576,222 614,222 Z"

$pClipFrontFrame = Combine-Geoms (RoundedRectGeom 276 196 112 112 14 -36) (RoundedRectGeom 300 220 64 64 6 -36) ([System.Windows.Media.GeometryCombineMode]::Exclude)
$pClipFrontMoat  = RoundedRectGeom 260 180 144 144 20 -36
$pClipBackRaw    = Combine-Geoms (RoundedRectGeom 368 150 82 82 11 -36) (RoundedRectGeom 388 170 42 42 5 -36) ([System.Windows.Media.GeometryCombineMode]::Exclude)
$pClipBackClean  = Combine-Geoms (Combine-Geoms $pClipBackRaw $pClipFrontMoat ([System.Windows.Media.GeometryCombineMode]::Exclude)) $pCrownAndBangs ([System.Windows.Media.GeometryCombineMode]::Exclude)

$cEarOuter = CircleGeom 438 446 76
$cEarMoat  = CircleGeom 438 446 92
$pEarRing  = Combine-Geoms (CircleGeom 438 446 53) (CircleGeom 438 446 37) ([System.Windows.Media.GeometryCombineMode]::Exclude)
$cEarCore  = CircleGeom 438 446 27

$pMicLine = Geom "M 476,494 C 508,532 548,554 592,566"
$pMicTip  = RoundedRectGeom 582 554 38 22 11 15
$pMicMoat = $pMicLine.GetWidenedPathGeometry((New-Pen "#000000" 30))
$pMicMoat.Freeze()
$pMicFullMoat = Combine-Geoms $pMicMoat (RoundedRectGeom 574 546 54 38 18 15) ([System.Windows.Media.GeometryCombineMode]::Union)

$pNoteHoriz1 = RoundedRectGeom 566 756 84 36 14 0
$pNoteHoriz2 = RoundedRectGeom 638 686 100 36 14 0
$pNoteHoriz3 = RoundedRectGeom 722 616 90 36 14 0
$pWaveHoriz  = Geom "M 584,774 C 638,774 636,704 688,704 C 736,704 734,634 794,634"

$hairMaster = Combine-Geoms $pCrownAndBangs $pLeftTailClean ([System.Windows.Media.GeometryCombineMode]::Union)
$hairCarved = Combine-Geoms (Combine-Geoms (Combine-Geoms $hairMaster $pHeadbandMoat ([System.Windows.Media.GeometryCombineMode]::Exclude)) $cEarMoat ([System.Windows.Media.GeometryCombineMode]::Exclude)) $pClipFrontMoat ([System.Windows.Media.GeometryCombineMode]::Exclude)
$faceCarved = Combine-Geoms (Combine-Geoms (Combine-Geoms $pFaceProfile $hairMaster ([System.Windows.Media.GeometryCombineMode]::Exclude)) $cEarMoat ([System.Windows.Media.GeometryCombineMode]::Exclude)) $pMicFullMoat ([System.Windows.Media.GeometryCombineMode]::Exclude)

$bTeal    = New-SolidBrush "#39C5BB"
$bTealLt  = New-SolidBrush "#6CE5DC"
$bSlate   = New-SolidBrush "#2C3B57"
$bMagenta = New-SolidBrush "#E12885"

$dv = New-Object System.Windows.Media.DrawingVisual
$dc = $dv.RenderOpen()
$dc.DrawGeometry($null, (New-Pen "#39C5BB" 24), (Geom "M 480,74 A 438,438 0 0 1 924,412"))
$dc.DrawGeometry($null, (New-Pen "#39C5BB" 24), (Geom "M 548,948 A 438,438 0 0 1 132,292"))

$dc.PushTransform((New-Object System.Windows.Media.TranslateTransform(512, 512)))
$dc.PushTransform((New-Object System.Windows.Media.ScaleTransform(0.90, 0.90)))
$dc.PushTransform((New-Object System.Windows.Media.TranslateTransform(-500, -534)))

$dc.DrawGeometry($bMagenta, $null, $pClipBackClean)
$dc.DrawGeometry($bSlate,   $null, $faceCarved)
$dc.DrawGeometry($bTeal,    $null, $hairCarved)
$dc.DrawGeometry($bTeal,    $null, $pTwinTailRight)
$dc.DrawGeometry($bMagenta, $null, $pClipFrontFrame)
$dc.DrawGeometry($bSlate,   $null, $pHeadbandOuter)
$dc.DrawGeometry($bSlate,   $null, $cEarOuter)
$dc.DrawGeometry($bMagenta, $null, $pEarRing)
$dc.DrawGeometry($bTealLt,  $null, $cEarCore)
$dc.DrawGeometry($null, (New-Pen "#39C5BB" 13), $pMicLine)
$dc.DrawGeometry($bMagenta, $null, $pMicTip)
$dc.DrawGeometry($bTeal,    $null, $pNoteHoriz1)
$dc.DrawGeometry($bTealLt,  $null, $pNoteHoriz2)
$dc.DrawGeometry($bTeal,    $null, $pNoteHoriz3)
$dc.DrawGeometry($null, (New-Pen "#E12885" 15), $pWaveHoriz)

$dc.Pop(); $dc.Pop(); $dc.Pop()
$dc.Close()

$masterPath = Join-Path $OutDir "master_1024.png"
$rtb = New-Object System.Windows.Media.Imaging.RenderTargetBitmap(1024, 1024, 96, 96, [System.Windows.Media.PixelFormats]::Pbgra32)
$rtb.Render($dv)
$enc = New-Object System.Windows.Media.Imaging.PngBitmapEncoder
$enc.Frames.Add([System.Windows.Media.Imaging.BitmapFrame]::Create($rtb))
$fs = [System.IO.File]::Create($masterPath)
$enc.Save($fs)
$fs.Close()

# Downsample crisp anti-aliased multi-resolution frames via HighQualityBicubic
$src = [System.Drawing.Image]::FromFile($masterPath)
try {
    foreach ($sz in @(16, 24, 32, 48, 64, 128, 256)) {
        $bmp = New-Object System.Drawing.Bitmap($sz, $sz, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
        $g = [System.Drawing.Graphics]::FromImage($bmp)
        $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
        $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
        $g.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighQuality
        $g.Clear([System.Drawing.Color]::Transparent)
        $dst = [System.Drawing.Rectangle]::new(0, 0, $sz, $sz)
        $srcRect = [System.Drawing.Rectangle]::new(0, 0, 1024, 1024)
        $g.DrawImage($src, $dst, $srcRect, [System.Drawing.GraphicsUnit]::Pixel)
        $g.Dispose()
        $bmp.Save((Join-Path $OutDir "icon_${sz}.png"), [System.Drawing.Imaging.ImageFormat]::Png)
        $bmp.Dispose()
    }
} finally {
    $src.Dispose()
}
"""


def _pack_ico(frames: list[tuple[int, bytes]]) -> bytes:
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries = bytearray()
    payload = bytearray()
    for sz, png_bytes in frames:
        dim = 0 if sz >= 256 else sz
        entries.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png_bytes), offset))
        payload.extend(png_bytes)
        offset += len(png_bytes)
    return header + bytes(entries) + bytes(payload)


def build_icons(installer_dir: Path) -> tuple[Path, Path]:
    installer_dir.mkdir(parents=True, exist_ok=True)
    ps_exe = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    if not ps_exe.is_file():
        raise RuntimeError("Windows PowerShell is required to render WPF vector icons on Windows")

    with tempfile.TemporaryDirectory(prefix="kanaroll_icon_") as tmp:
        tmp_dir = Path(tmp)
        script_path = tmp_dir / "render_b3.ps1"
        script_path.write_text(_WPF_RENDER_PS1, encoding="utf-8")
        subprocess.run(
            [
                str(ps_exe),
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_path),
                "-OutDir",
                str(tmp_dir),
            ],
            check=True,
        )

        frames: list[tuple[int, bytes]] = []
        for sz in SIZES:
            frame_path = tmp_dir / f"icon_{sz}.png"
            if not frame_path.is_file():
                raise RuntimeError(f"Expected rendered frame missing: {frame_path}")
            frames.append((sz, frame_path.read_bytes()))

    png_path = installer_dir / "icon.png"
    png_path.write_bytes(frames[-1][1])

    ico_path = installer_dir / "icon.ico"
    ico_path.write_bytes(_pack_ico(frames))
    return ico_path, png_path


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    ico, png = build_icons(root / "installer")
    print(f"Generated {ico} ({ico.stat().st_size} bytes) and {png} ({png.stat().st_size} bytes)")
