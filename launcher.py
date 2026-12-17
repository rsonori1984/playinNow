"""Fluxo com interface gráfica: pergunta o modo e abre janela e/ou painel do OBS."""
from __future__ import annotations

# from curses import window
import sys

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
from PySide6.QtGui import QIcon

from panels import ControlWindow, ModeDialog
from server import State, log, start_server
from settings import Settings
from window import NowPlaying
from pathlib import Path

def resource_path(relative_path):
    base_path = getattr(
        sys,
        "_MEIPASS",
        Path(__file__).resolve().parent
    )
    return str(Path(base_path) / relative_path)


def run_gui(args, settings: Settings) -> None:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)
    # app.setWindowIcon(QIcon(resource_path("assets/imgs/icon.png")))
    icon = QIcon(resource_path("assets/imgs/icon.png"))
    app.setWindowIcon(icon)
    mode = args.mode
    if mode is None:
        dialog = ModeDialog(settings.mode)
        if dialog.exec() != QDialog.Accepted:
            sys.exit(0)
        mode = dialog.mode()
    settings.mode = mode

    selected = args.player or settings.player  # --player vence a fonte lembrada
    obs = mode in ("obs", "both")
    state = State(args.text_file) if (obs or args.text_file) else None

    url = None
    if obs:
        try:
            start_server(state, args.host, args.port)
        except OSError as e:
            QMessageBox.critical(
                None,
                "Não foi possível iniciar o servidor",
                f"A porta {args.port} não pôde ser aberta em {args.host}.\n\n{e}\n\n"
                "Feche o outro programa que usa essa porta ou inicie com --port <outra porta>.",
            )
            sys.exit(1)
        shown = "127.0.0.1" if args.host in ("0.0.0.0", "") else args.host
        url = f"http://{shown}:{args.port}/overlay"
        log(f"Overlay OBS:  {url}")

    lookup = not args.no_album_lookup
    if mode == "obs":
        window = ControlWindow(state, url, selected, lookup, settings)
    else:
        window = NowPlaying(state, selected, lookup, settings, obs_url=url)
    window.setWindowIcon(icon)
    window.show()
    sys.exit(app.exec())
