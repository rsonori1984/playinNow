"""Configurações persistentes: modo de execução e última fonte de áudio.

Arquivo: %APPDATA%\\playinNow\\settings.json (Windows) ou ~/.config/playinNow/settings.json (Linux).
Qualquer problema de leitura/escrita é ignorado: o app só deixa de lembrar.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Optional

MODES = ("window", "obs", "both")


def config_dir() -> Path:
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "playinNow"


class Settings:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else config_dir() / "settings.json"
        self._data: dict = {}
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        self._data = data if isinstance(data, dict) else {}

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass

    def _set(self, key: str, value) -> None:
        if self._data.get(key) == value:
            return
        self._data[key] = value
        self.save()

    @property
    def mode(self) -> Optional[str]:
        value = self._data.get("mode")
        return value if value in MODES else None

    @mode.setter
    def mode(self, value: Optional[str]) -> None:
        self._set("mode", value if value in MODES else None)

    @property
    def always_on_top(self) -> bool:
        """Janela principal sempre no topo (padrão: desligado)."""
        return self._data.get("always_on_top") is True

    @always_on_top.setter
    def always_on_top(self, value: bool) -> None:
        self._set("always_on_top", bool(value))

    @property
    def minimize_to_tray(self) -> bool:
        """Minimiza para a área de bandeja ao fechar a janela."""
        return self._data.get("minimize_to_tray") is True

    @minimize_to_tray.setter
    def minimize_to_tray(self, value: bool) -> None:
        self._set("minimize_to_tray", bool(value))

    @property
    def player(self) -> Optional[str]:
        """Última fonte escolhida; None = Automático."""
        value = self._data.get("player")
        return value if isinstance(value, str) and value else None

    @player.setter
    def player(self, value: Optional[str]) -> None:
        self._set("player", value or None)
