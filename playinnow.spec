# -*- mode: python ; coding: utf-8 -*-
# Gera um único executável: dist/playinNow (Linux) ou dist/playinNow.exe (Windows).
#   pip install -r requirements.txt pyinstaller
#   pyinstaller playinnow.spec --noconfirm
import sys

from PyInstaller.utils.hooks import collect_submodules

hiddenimports = ["server", "window", "panels", "launcher", "album_lookup", "settings", "providers"]
if sys.platform.startswith("win"):
    hiddenimports += collect_submodules("winsdk")  # módulos WinRT carregados dinamicamente

a = Analysis(
    ["main.py"],
    pathex=["."],
    datas=[
    ("overlay.html", "."),
    ("assets/imgs/icon.png", "assets/imgs"),],  # página do overlay servida ao OBS
    hiddenimports=hiddenimports,
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="playinNow",
    icon="assets/icons/icon.ico",
    debug=False,
    strip=False,
    upx=False,
    console=False,  # janela gráfica, sem terminal no Windows
)