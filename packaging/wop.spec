# -*- mode: python ; coding: utf-8 -*-
# PyInstaller: Windows Optimizer Pro em pasta única (--onedir), sem console (Etapa 6A).
# Uso: packaging\build.ps1 (compila a interface antes). Saída: packaging\dist\WindowsOptimizerPro\
#
# - A interface vai como ui\index.html (arquivo único do Vite), lida por desktop/app.py via sys._MEIPASS.
# - Migrações do banco, bases de conhecimento (.json) e a marca dos relatórios (.png) vão como dados do pacote wop_engine
#   (lidos com importlib.resources).
# - Sem UPX (antivírus costumam desconfiar) e sem pedir administrador ao abrir: o app roda como usuário
#   comum e só o processo de cada operação aprovada pede o UAC (ARCHITECTURE 3.2).

import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

ROOT = Path(SPECPATH).parent
ENGINE = ROOT / "engine"
UI_INDEX = ROOT / "ui" / "dist" / "index.html"
if not UI_INDEX.is_file():
    raise SystemExit(f"Interface não compilada: {UI_INDEX} (rode npm run build em ui)")

VERSION = re.search(r'__version__ = "([^"]+)"', (ENGINE / "wop_engine" / "__init__.py").read_text(encoding="utf-8")).group(1)
NUMS = tuple(int(x) for x in VERSION.split(".")) + (0,) * (4 - len(VERSION.split(".")))

version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=NUMS, prodvers=NUMS),
    kids=[
        StringFileInfo([StringTable("041604B0", [  # português (Brasil), Unicode
            StringStruct("CompanyName", "JK Systems"),
            StringStruct("FileDescription", "Windows Optimizer Pro"),
            StringStruct("FileVersion", VERSION),
            StringStruct("InternalName", "WindowsOptimizerPro"),
            StringStruct("LegalCopyright", "© 2026 JK Systems"),
            StringStruct("OriginalFilename", "WindowsOptimizerPro.exe"),
            StringStruct("ProductName", "Windows Optimizer Pro"),
            StringStruct("ProductVersion", VERSION),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0416, 1200])]),
    ],
)

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ENGINE)],
    binaries=[],
    datas=[(str(UI_INDEX), "ui")] + collect_data_files("wop_engine", includes=["**/*.sql", "**/*.json", "**/*.png"]),
    hiddenimports=collect_submodules("wop_engine") + [
        "webview.platforms.winforms", "webview.platforms.edgechromium", "clr",
        "win32com.shell.shell", "win32com.shell.shellcon", "win32timezone",
    ],
    excludes=["tkinter", "unittest", "pydoc_data", "pytest", "PyInstaller"],
    noarchive=False,
    optimize=0,  # docstrings e asserts mantidos: o motor usa assert em verificações
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="WindowsOptimizerPro",
    icon=str(ROOT / "packaging" / "wop.ico"),
    version=version_info,
    console=False,
    disable_windowed_traceback=False,
    upx=False,
    uac_admin=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="WindowsOptimizerPro")
