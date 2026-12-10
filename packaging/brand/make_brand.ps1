# Gera as imagens da marca JK Systems a partir do logo (packaging\brand\jk-systems-logo.png).
# Usa só o System.Drawing do Windows. Saída:
#   packaging\brand\icon_<N>.png              quadros do ícone (o .ico é montado por packaging\make_icon.py)
#   packaging\brand\wizard_large*.bmp/_small*.bmp   imagens do instalador (100% e 200%)
#   ui\src\assets\jk-mark.png                  monograma para a barra lateral (64 px)
#   ui\src\assets\jk-logo.jpg                  logo completo para Configurações › Sobre (360 px)
#   engine\wop_engine\reports\assets\jk-mark.png   monograma dos relatórios (64 px)
# Uso (na raiz do projeto): powershell -ExecutionPolicy Bypass -File packaging\brand\make_brand.ps1
# Este arquivo precisa ser salvo em UTF-8 COM BOM (o PowerShell 5.1 lê sem BOM como ANSI).
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing
Add-Type -ReferencedAssemblies System.Drawing -TypeDefinition @"
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;

public static class JkBrand {
    // Recorta a área do monograma e transforma o fundo escuro em transparência: a opacidade vem do canal
    // mais claro do pixel (letras brancas e azuis ficam; o azul-marinho do fundo e as linhas finas somem).
    public static Bitmap ExtractMark(Bitmap src, Rectangle area, int lo, int hi) {
        Bitmap crop = src.Clone(area, PixelFormat.Format32bppArgb);
        Rectangle r = new Rectangle(0, 0, crop.Width, crop.Height);
        BitmapData d = crop.LockBits(r, ImageLockMode.ReadWrite, PixelFormat.Format32bppArgb);
        int n = d.Stride * d.Height;
        byte[] px = new byte[n];
        Marshal.Copy(d.Scan0, px, 0, n);
        for (int i = 0; i < n; i += 4) {
            int b = px[i], g = px[i + 1], rr = px[i + 2];
            int m = Math.Max(rr, Math.Max(g, b));
            int a = m <= lo ? 0 : (m >= hi ? 255 : (m - lo) * 255 / (hi - lo));
            px[i + 3] = (byte)a;
        }
        Marshal.Copy(px, 0, d.Scan0, n);
        crop.UnlockBits(d);
        return crop;
    }
}
"@

$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$brand = $PSScriptRoot
$src = [System.Drawing.Bitmap]::FromFile((Join-Path $brand "jk-systems-logo.png"))

$BG = [System.Drawing.Color]::FromArgb(255, 4, 11, 32)        # azul-marinho do fundo do logo
$RING = [System.Drawing.Color]::FromArgb(255, 18, 150, 255)    # azul do anel
$GLOW = [System.Drawing.Color]::FromArgb(90, 18, 150, 255)

function New-Canvas([int]$w, [int]$h) {
    $bmp = New-Object System.Drawing.Bitmap $w, $h, ([System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = "AntiAlias"; $g.InterpolationMode = "HighQualityBicubic"
    $g.PixelOffsetMode = "HighQuality"; $g.CompositingQuality = "HighQuality"
    return @($bmp, $g)
}

function Resize([System.Drawing.Image]$img, [int]$w, [int]$h) {
    $bmp, $g = New-Canvas $w $h
    $g.DrawImage($img, 0, 0, $w, $h); $g.Dispose()
    return $bmp
}

# Monograma "JK" sem o fundo (as letras ocupam x 370–895, y 364–694 no logo de 1254 px).
# O recorte começa em x 366 para não pegar as linhas de onda à esquerda do J.
$mark = [JkBrand]::ExtractMark($src, (New-Object System.Drawing.Rectangle 366, 350, 542, 360), 100, 185)

# Ícone mestre 1024 px: disco escuro + anel azul (com brilho opcional) + monograma
function New-IconMaster([double]$ringScale, [double]$markScale, [bool]$withGlow) {
    $S = 1024
    $bmp, $g = New-Canvas $S $S
    $ringW = [single](44 * $ringScale)
    $pad = [single](40 + $ringW / 2)
    $g.FillEllipse((New-Object System.Drawing.SolidBrush $BG), $pad, $pad, $S - 2 * $pad, $S - 2 * $pad)
    if ($withGlow) { $g.DrawEllipse((New-Object System.Drawing.Pen $GLOW, ($ringW * 1.9)), $pad, $pad, $S - 2 * $pad, $S - 2 * $pad) }
    $g.DrawEllipse((New-Object System.Drawing.Pen $RING, $ringW), $pad, $pad, $S - 2 * $pad, $S - 2 * $pad)
    $mw = [int]($S * $markScale); $mh = [int]($mw * $mark.Height / $mark.Width)
    $g.DrawImage($mark, [int](($S - $mw) / 2 + $S * 0.01), [int](($S - $mh) / 2), $mw, $mh)
    $g.Dispose()
    return $bmp
}
$master = New-IconMaster 1.0 0.64 $true
$masterSmall = New-IconMaster 1.25 0.74 $false   # 16–32 px: sem brilho e letras maiores, para ficarem legíveis

foreach ($n in 16, 20, 24, 32, 40, 48, 64, 128, 256) {
    $m = $(if ($n -le 32) { $masterSmall } else { $master })
    $f = Resize $m $n $n
    $f.Save((Join-Path $brand "icon_$n.png"), [System.Drawing.Imaging.ImageFormat]::Png); $f.Dispose()
}

# Interface e relatórios
$ui = Join-Path $root "ui\src\assets"; New-Item -ItemType Directory -Force $ui | Out-Null
$rep = Join-Path $root "engine\wop_engine\reports\assets"; New-Item -ItemType Directory -Force $rep | Out-Null
$m64 = Resize $master 64 64
$m64.Save((Join-Path $ui "jk-mark.png"), [System.Drawing.Imaging.ImageFormat]::Png)
$m64.Save((Join-Path $rep "jk-mark.png"), [System.Drawing.Imaging.ImageFormat]::Png); $m64.Dispose()

$logo = Resize $src 360 360
$jpeg = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object MimeType -eq "image/jpeg"
$q = New-Object System.Drawing.Imaging.EncoderParameters 1
$q.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter ([System.Drawing.Imaging.Encoder]::Quality), 86L
$logo.Save((Join-Path $ui "jk-logo.jpg"), $jpeg, $q); $logo.Dispose()

# Instalador (Inno Setup): lateral da boas-vindas 164x314 e canto 55x55, em 100% e 200%
function Save-Bmp24([System.Drawing.Bitmap]$bmp, [string]$path) {
    $out = New-Object System.Drawing.Bitmap $bmp.Width, $bmp.Height, ([System.Drawing.Imaging.PixelFormat]::Format24bppRgb)
    $g = [System.Drawing.Graphics]::FromImage($out); $g.Clear($BG); $g.DrawImage($bmp, 0, 0, $bmp.Width, $bmp.Height); $g.Dispose()
    $out.Save($path, [System.Drawing.Imaging.ImageFormat]::Bmp); $out.Dispose()
}
foreach ($k in 1, 2) {
    $w = 164 * $k; $h = 314 * $k
    $bmp, $g = New-Canvas $w $h
    $g.Clear([System.Drawing.Color]::FromArgb(255, 0, 4, 18))   # mesmo tom das bordas do logo
    $side = $w - 8 * $k
    $g.DrawImage($src, [int](($w - $side) / 2), [int](($h - $side) / 2), $side, $side)
    $g.Dispose()
    $suffix = $(if ($k -eq 1) { "" } else { "_200" })
    Save-Bmp24 $bmp (Join-Path $brand "wizard_large$suffix.bmp"); $bmp.Dispose()
    $s = Resize $master (55 * $k) (55 * $k)
    Save-Bmp24 $s (Join-Path $brand "wizard_small$suffix.bmp"); $s.Dispose()
}

$master.Dispose(); $masterSmall.Dispose(); $mark.Dispose(); $src.Dispose()
Write-Host "Marca gerada em $brand, $ui e $rep"
