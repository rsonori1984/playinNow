# -*- mode: python ; coding: utf-8 -*-
# Gera um único executável: dist/playinNow (Linux) ou dist/playinNow.exe (Windows).
#   pip install -r requirements.txt pyinstaller
#   pyinstaller playinnow.spec --noconfirm
import sys

from PyInstaller.utils.hooks import collect_submodules

sys.path.insert(0, SPECPATH)  # para importar version.py ao rodar o pyinstaller de outra pasta
from version import APP_NAME, __version__

hiddenimports = ["server", "window", "panels", "launcher", "album_lookup", "settings", "providers", "version"]
if sys.platform.startswith("win"):
    hiddenimports += collect_submodules("winsdk")  # módulos WinRT carregados dinamicamente

# Propriedades do .exe no Windows (botão direito > Propriedades > Detalhes)
version_info = None
if sys.platform.startswith("win"):
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    numbers = tuple(int(p) for p in __version__.split(".")) + (0,)
    version_info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo(
                [
                    StringTable(
                        "040904B0",
                        [
                            StringStruct("FileDescription", APP_NAME),
                            StringStruct("FileVersion", __version__),
                            StringStruct("InternalName", APP_NAME),
                            StringStruct("OriginalFilename", APP_NAME + ".exe"),
                            StringStruct("ProductName", APP_NAME),
                            StringStruct("ProductVersion", __version__),
                        ],
                    )
                ]
            ),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )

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
    version=version_info,  # None fora do Windows
    debug=False,
    strip=False,
    upx=False,
    console=False,  # janela gráfica, sem terminal no Windows
)