# Now Playing

Janela flutuante que mostra a música tocando no sistema: capa (com fundo desfocado),
título, artista, álbum, app de origem e barra de progresso.

## Como funciona

| SO      | Fonte dos dados                                   | Requisito                     |
|---------|---------------------------------------------------|-------------------------------|
| Windows | SMTC (Global System Media Transport Controls)     | `pip install winsdk`          |
| Linux   | MPRIS via `playerctl`                             | `sudo apt install playerctl`  |

Funciona com qualquer app/aba que publique metadados de mídia: Spotify, YouTube/YT Music
no Chrome/Firefox/Edge, VLC, Apple Music, etc.

## Rodar

```bash
python -m venv .venv
# Linux:   source .venv/bin/activate
# Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Arraste para mover e redimensione pelas bordas. Clique com o botão direito para escolher a
**Fonte de áudio** (Automático ou um player MPRIS detectado, como Rambox ou Brave), alternar
"Sempre no topo" ou sair. Ao escolher um player, o app não troca para outra fonte se ele parar.

## Integração com o OBS

```bash
python main.py --obs                 # janela + servidor
python main.py --obs --headless      # só o servidor (não precisa de PySide6)
python main.py --obs --headless --player rambox.instance123
```

Use `playerctl -l` para descobrir o identificador do player a passar em `--player`.
Na janela, a seleção da fonte também controla os dados enviados ao OBS.

**Opção 1 – Browser Source (recomendado):** no OBS, Fontes > + > Navegador, URL
`http://127.0.0.1:8765/overlay`, largura 620 e altura 220 (ajuste esses valores nas
propriedades da fonte Browser para redimensionar o overlay). Capa, textos e barra de progresso
se ampliam ou reduzem junto com a janela e com as dimensões da fonte; títulos longos rolam
automaticamente como um letreiro. O fundo é transparente.
Para manter o texto nítido, configure a fonte Browser no tamanho final usado na cena e evite
redimensioná-la com escala no OBS; se a saída de vídeo for reduzida, use o filtro Lanczos em
Configurações > Vídeo.
Parâmetros opcionais na URL:

- `?hide=album,source,progress` esconde campos
- `?accent=ff5577` cor fixa da barra (senão usa a cor da capa)
- `?scale=1.2` escala do cartão
- `?autohide=1&hold=0` some quando nada estiver tocando (ou pausado)

**Opção 2 – Fonte de Texto:** `python main.py --obs --text-file nowplaying.txt`, e no OBS
use Texto (GDI+/FreeType2) > "Ler de arquivo". O arquivo fica vazio quando pausado.

Endpoints: `/overlay`, `/api/now` (JSON), `/cover` (imagem). Use `--port` para trocar a porta.
O servidor escuta só em 127.0.0.1; se o OBS rodar em outra máquina, use `--host 0.0.0.0`.

## Próximos passos possíveis

- Letras sincronizadas (LRCLIB API)
- Identificação por áudio (fingerprint, ex.: `shazamio`) para mídia sem metadados
- Controles play/pause/próxima (SMTC `try_toggle_play_pause_async`, `playerctl play-pause`)
- Modo overlay transparente / integração com OBS
