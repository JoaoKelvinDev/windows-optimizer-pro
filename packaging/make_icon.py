"""Gera packaging/wop.ico (Etapa 6A) só com a biblioteca padrão: medidor em arco sobre fundo escuro.

Cores da interface (ui/src/index.css): fundo #12151c, borda #232836, destaque #4c9dff, ponteiro #e6e9ef.
Cada tamanho é desenhado separadamente com superamostragem 4×4 (bordas suaves também em 16 px) e gravado
como PNG dentro do .ico (formato aceito pelo Windows desde o Vista).

Uso: python packaging/make_icon.py
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
SS = 4  # superamostragem por eixo

BG = (0x12, 0x15, 0x1C)
BORDER = (0x2A, 0x31, 0x42)
TRACK = (0x2A, 0x31, 0x42)
ACCENT = (0x4C, 0x9D, 0xFF)
NEEDLE = (0xE6, 0xE9, 0xEF)

CX, CY = 0.5, 0.56        # centro do medidor (frações do lado)
R, RING = 0.29, 0.085     # raio e espessura do arco
START, SWEEP = 225.0, 270.0  # arco de 225° até -45° (abertura embaixo)
LEVEL = 0.72              # fração do arco preenchida


def _rounded_rect_sd(x: float, y: float, inset: float, radius: float) -> float:
    """Distância com sinal até um quadrado arredondado de lado 1 - 2*inset (negativa = dentro)."""
    half = 0.5 - inset
    qx = abs(x - 0.5) - (half - radius)
    qy = abs(y - 0.5) - (half - radius)
    outside = math.hypot(max(qx, 0.0), max(qy, 0.0))
    return outside + min(max(qx, qy), 0.0) - radius


def _angle_of(x: float, y: float) -> float:
    """Ângulo em graus no sentido matemático (y para cima), 0..360."""
    return math.degrees(math.atan2(CY - y, x - CX)) % 360.0


def _on_arc(a: float, start: float, sweep: float) -> bool:
    """O ângulo `a` está no arco que sai de `start` e anda `sweep` graus no sentido horário?"""
    return (start - a) % 360.0 <= sweep


def _seg_dist(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _sample(x: float, y: float, size: int) -> tuple[tuple[int, int, int], float]:
    """Cor e opacidade de um ponto (coordenadas 0..1)."""
    small = size <= 24
    inset = 0.02
    radius = 0.22
    sd = _rounded_rect_sd(x, y, inset, radius)
    if sd > 0:
        return (0, 0, 0), 0.0
    color = BORDER if (sd > -0.035 and not small) else BG

    ring = RING * (1.25 if small else 1.0)
    d = math.hypot(x - CX, y - CY)
    a = _angle_of(x, y)
    end_angle = (START - SWEEP * LEVEL) % 360.0
    # arco com pontas arredondadas
    in_ring = abs(d - R) <= ring / 2 and _on_arc(a, START, SWEEP)
    for ang in (START, (START - SWEEP) % 360.0):
        ex = CX + R * math.cos(math.radians(ang))
        ey = CY - R * math.sin(math.radians(ang))
        if math.hypot(x - ex, y - ey) <= ring / 2:
            in_ring = True
    if in_ring:
        filled = _on_arc(a, START, SWEEP * LEVEL) or math.hypot(
            x - (CX + R * math.cos(math.radians(START))), y - (CY - R * math.sin(math.radians(START)))) <= ring / 2
        color = ACCENT if filled else TRACK

    # ponteiro até o nível atual
    nx = CX + (R - ring * 0.9) * math.cos(math.radians(end_angle))
    ny = CY - (R - ring * 0.9) * math.sin(math.radians(end_angle))
    if _seg_dist(x, y, CX, CY, nx, ny) <= (0.05 if small else 0.034):
        color = NEEDLE
    if d <= (0.085 if small else 0.065):
        color = NEEDLE
    return color, 1.0


def render(size: int) -> bytes:
    rows = []
    for py in range(size):
        row = bytearray([0])  # filtro PNG "nenhum"
        for px in range(size):
            r = g = b = a = 0.0
            for sy in range(SS):
                for sx in range(SS):
                    x = (px + (sx + 0.5) / SS) / size
                    y = (py + (sy + 0.5) / SS) / size
                    (cr, cg, cb), ca = _sample(x, y, size)
                    r += cr * ca
                    g += cg * ca
                    b += cb * ca
                    a += ca
            n = SS * SS
            if a:
                row += bytes((round(r / a), round(g / a), round(b / a), round(255 * a / n)))
            else:
                row += b"\0\0\0\0"
        rows.append(bytes(row))
    return _png(size, b"".join(rows))


def _png(size: int, raw: bytes) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # RGBA 8 bits
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def build_ico(path: Path) -> None:
    images = [(s, render(s)) for s in SIZES]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, png in images:
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset + len(blobs))
        blobs += png
    path.write_bytes(header + entries + blobs)


if __name__ == "__main__":
    out = Path(__file__).with_name("wop.ico")
    build_ico(out)
    print(f"{out} ({out.stat().st_size} bytes)")
