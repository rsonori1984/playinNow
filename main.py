"""Now Playing - monitor de música com integração ao OBS.

Exemplos:
  python main.py                    # só a janela flutuante
  python main.py --obs              # janela + servidor para o OBS
  python main.py --obs --headless   # só o servidor (sem janela, sem PySide6)
  python main.py --obs --text-file nowplaying.txt
  python main.py --obs --player rambox.instance123
"""
import argparse
import sys


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--obs", action="store_true", help="liga o servidor HTTP do overlay")
    ap.add_argument("--headless", action="store_true", help="sem janela (implica --obs)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--player", help="player MPRIS a usar (consulte `playerctl -l`)")
    ap.add_argument("--text-file", help='grava "Artista - Título" neste arquivo (fonte de Texto do OBS)')
    a = ap.parse_args()

    if a.player and not sys.platform.startswith("linux"):
        ap.error("--player só está disponível no Linux")

    state = None
    if a.obs or a.headless or a.text_file:
        from server import State, start_server

        state = State(a.text_file)
        if a.obs or a.headless:
            start_server(state, a.host, a.port)
            print(f"Overlay OBS:  http://{a.host}:{a.port}/overlay")

    if a.headless:
        from server import run_headless

        try:
            run_headless(state, selected_player=a.player)
        except KeyboardInterrupt:
            sys.exit(0)
    else:
        from window import run

        run(state, selected_player=a.player)


if __name__ == "__main__":
    main()
