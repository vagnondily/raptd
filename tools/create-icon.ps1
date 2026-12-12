$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$root = Split-Path -Parent $PSScriptRoot

function New-VStreamIcon([string]$Path) {
    $folder = Split-Path -Parent $Path
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    $bitmap = [System.Drawing.Bitmap]::new(256, 256)
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $graphics.Clear([System.Drawing.Color]::FromArgb(255, 9, 9, 11))
    $gold = [System.Drawing.Color]::FromArgb(255, 215, 188, 131)
    $pen = [System.Drawing.Pen]::new($gold, 6)
    $graphics.DrawEllipse($pen, 18, 18, 220, 220)
    $font = [System.Drawing.Font]::new('Georgia', 92, [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
    $brush = [System.Drawing.SolidBrush]::new($gold)
    $format = [System.Drawing.StringFormat]::new()
    $format.Alignment = [System.Drawing.StringAlignment]::Center
    $format.LineAlignment = [System.Drawing.StringAlignment]::Center
    $graphics.DrawString('VF', $font, $brush, [System.Drawing.RectangleF]::new(28, 46, 200, 150), $format)
    $graphics.DrawLine($pen, 78, 193, 178, 193)
    $bitmap.Save($Path, [System.Drawing.Imaging.ImageFormat]::Png)
    $format.Dispose(); $brush.Dispose(); $font.Dispose(); $pen.Dispose(); $graphics.Dispose(); $bitmap.Dispose()
}

New-VStreamIcon (Join-Path $root 'resources\icon.png')
New-VStreamIcon (Join-Path $root 'repository.vstreamflow\resources\icon.png')
