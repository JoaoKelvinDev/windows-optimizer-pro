"""Monta packaging/wop.ico com os quadros do monograma JK Systems (packaging/brand/icon_<N>.png).

Os quadros são gerados por packaging/brand/make_brand.ps1 a partir do logo. Cada tamanho vai como PNG
dentro do .ico (formato aceito pelo Windows desde o Vista). Só biblioteca padrão.

Uso: python packaging/make_icon.py
"""

from __future__ import annotations

import struct
from pathlib import Path

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
BRAND = Path(__file__).with_name("brand")


def _png_size(data: bytes) -> tuple[int, int]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("não é PNG")
    return struct.unpack(">II", data[16:24])


def build_ico(path: Path) -> None:
    images = []
    for size in SIZES:
        png = (BRAND / f"icon_{size}.png").read_bytes()
        if _png_size(png) != (size, size):
            raise ValueError(f"icon_{size}.png não tem {size}x{size}")
        images.append((size, png))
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
