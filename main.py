"""playinNow - monitor de música com janela flutuante e overlay para o OBS.

Sem opções, pergunta como você quer usar (janela, somente OBS ou ambos).

Exemplos:
  python main.py                        # pergunta o modo
  python main.py --mode window          # só a janela flutuante
  python main.py --mode obs             # sem janela principal: servidor web + painel do OBS
  python main.py --mode both            # janela + servidor web (igual a --obs)
  python main.py --headless             # só o servidor, no terminal (sem PySide6)
  python main.py --mode obs --player deezer --port 8766
  python main.py --headless --text-file nowplaying.txt
"""
import argparse
import sys

from version import __version__


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"playinNow {__version__}")
    ap.add_argument("--mode", choices=("window", "obs", "both"), help="pula a pergunta de modo")
    ap.add_argument("--obs", action="store_true", help="atalho para --mode both")
    ap.add_argument("--headless", action="store_true", help="só o servidor, sem nenhuma interface gráfica")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument(
        "--player",
        help="fonte de mídia a usar. Linux: nome em `playerctl -l`; Windows: nome do app (ex.: deezer). "
        "Sem esta opção, usa a última fonte escolhida no menu",
    )
    ap.add_argument(
        "--no-album-lookup",
        action="store_true",
        help="não busca o álbum online quando o player não informa (padrão: busca no Deezer)",
    )
    ap.add_argument("--text-file", help='grava "Artista - Título" neste arquivo (fonte de Texto do OBS)')
    a = ap.parse_args()
    if a.obs and not a.mode:
        a.mode = "both"

    from settings import Settings

    settings = Settings()

    if a.headless:
        from server import State, log, run_headless, start_server

        state = State(a.text_file)
        try:
            start_server(state, a.host, a.port)
        except OSError as e:
            log(f"erro: não foi possível abrir {a.host}:{a.port}: {e}")
            sys.exit(1)
        log(f"Overlay OBS:  http://{a.host}:{a.port}/overlay")
        try:
            run_headless(
                state,
                selected_player=a.player or settings.player,
                album_lookup=not a.no_album_lookup,
            )
        except KeyboardInterrupt:
            sys.exit(0)
    else:
        from launcher import run_gui

        run_gui(a, settings)


if __name__ == "__main__":
    main()
