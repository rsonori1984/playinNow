# Playin' Now 

Janela flutuante que mostra a música tocando no sistema: capa (com fundo desfocado),
título, artista, álbum e barra de progresso.

## Como funciona

| SO      | Fonte dos dados                                   | Requisito                     |
|---------|---------------------------------------------------|-------------------------------|
| Windows | SMTC (Global System Media Transport Controls)     | `pip install winsdk`          |
| Linux   | MPRIS via `playerctl`                             | `sudo apt install playerctl`  |

Funciona com qualquer app/aba que publique metadados de mídia: Spotify, YouTube/YT Music
no Chrome/Firefox/Edge, VLC, Apple Music, etc.

## Rodar

Use Python 3.12: `winsdk` e PySide6 ainda não têm pacotes para versões mais novas.

```bash
# Linux
python3.12 -m venv .venv
source .venv/bin/activate
```

No Windows:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Depois, em qualquer sistema:

```bash
pip install -r requirements.txt
python main.py
```

Arraste para mover e redimensione pelas bordas. Clique com o botão direito para escolher a
**Fonte de áudio** (Automático ou um app detectado, como Spotify, Deezer ou Brave), alternar
"Sempre no topo" ou sair. Ao escolher um player, o app não troca para outra fonte se ele parar.

## Modos de execução

Ao abrir sem opções, o app pergunta como você quer usar (a última escolha vem marcada):

- **Janela principal:** só a janela flutuante.
- **Somente OBS:** sem janela principal. Abre o servidor web para o OBS e um painel pequeno com o
  link para copiar, a escolha da fonte de áudio e o botão Sair.
- **Janela principal e OBS:** os dois. No menu da janela (botão direito) há "Copiar URL do OBS".

Para pular a pergunta: `--mode window`, `--mode obs` ou `--mode both` (`--obs` é o mesmo que `--mode both`).

## Versões

A versão do app fica em um só lugar, o `version.py` (formato `MAJOR.MINOR.PATCH`), e aparece em
`--version`, no título do diálogo inicial e do painel do OBS, no menu da janela e nas propriedades do
`.exe` do Windows. O histórico está no `CHANGELOG.md`.

Para lançar uma versão nova (por exemplo, `1.1.0`):

```bash
python tools/bump_version.py 1.1.0     # atualiza version.py e fecha a seção "Não lançado" do CHANGELOG
git commit -am "versão 1.1.0"
git tag v1.1.0 && git push && git push --tags
```

Ao enviar a tag, o GitHub Actions confere se ela bate com o `version.py`, roda os testes, gera os
executáveis `playinNow-1.1.0-linux` e `playinNow-1.1.0-windows.exe` e os publica na página de Releases.
No Linux, depois de baixar, dê permissão de execução: `chmod +x playinNow-1.1.0-linux`.
Durante o desenvolvimento, anote as mudanças na seção "Não lançado" do CHANGELOG.

## Capa ou cores que não atualizaram

Se a capa ou as cores ficarem de uma faixa antiga, use **Atualizar capa e cores**: no menu da janela
(botão direito) ou no botão do painel do modo OBS. Ele relê a capa, busca o álbum de novo e recarrega
o overlay do OBS. O app também faz isso sozinho: relê a capa por alguns segundos depois de cada troca
de faixa (o Windows costuma publicar o título antes da capa nova) e descarta o cache quando a faixa muda.

## Fonte de áudio lembrada

A fonte escolhida no menu (ou no painel do modo OBS) é salva e usada na próxima abertura. Se ela não
estiver disponível (por exemplo, o Deezer está fechado), o app avisa com uma mensagem e mostra
"Fonte indisponível" no lugar da música. Ele não troca de fonte sozinho: quando o app abrir, a leitura
volta automaticamente, ou você escolhe outra no menu. A opção `--player` vale só para aquela execução.

O **Sempre no topo** (menu da janela) também é lembrado e começa desligado.

As configurações ficam em `%APPDATA%\playinNow\settings.json` (Windows) ou
`~/.config/playinNow/settings.json` (Linux). Apague o arquivo para esquecer tudo.

## Executáveis (Linux e Windows)

O executável é gerado com PyInstaller e já inclui Python, PySide6 e o overlay:

```bash
pip install -r requirements.txt pyinstaller
pyinstaller playinnow.spec --noconfirm
# resultado: dist/playinNow (Linux) ou dist/playinNow.exe (Windows)
```

Cada sistema gera o próprio executável (não dá para gerar o do Windows no Linux e vice-versa). O
workflow `.github/workflows/build.yml` faz os dois: em *Actions > build > Run workflow* (ou ao criar
uma tag `v*`), baixe os arquivos em *Artifacts*. Ele usa Python 3.12.

- **Linux:** ainda precisa do `playerctl` instalado no sistema (`sudo apt install playerctl`).
- **Windows:** o executável não é assinado, então o SmartScreen pode avisar na primeira vez
  ("Mais informações" > "Executar assim mesmo").
- O executável aceita as mesmas opções (`--mode`, `--player`, `--port`...). No Windows ele não abre
  terminal, então mensagens de erro de linha de comando não aparecem.

## Integração com o OBS

```bash
python main.py --obs                 # janela + servidor
python main.py --obs --headless      # só o servidor (não precisa de PySide6)
python main.py --obs --headless --player rambox.instance123
```

Em `--player`, no Linux use um nome listado por `playerctl -l`; no Windows use o nome do app
(ex.: `--player deezer`) ou o identificador completo que aparece no menu.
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

- `?hide=album,progress` esconde campos
- `?accent=ff5577` cor fixa da barra (senão usa a cor da capa)
- `?scale=1.2` escala do cartão
- `?autohide=1&hold=0` some quando nada estiver tocando (ou pausado)

**Álbum:** alguns apps (como o Deezer no Windows) não informam o álbum. Nesse caso o app
consulta a API pública do Deezer com artista e título, uma vez por faixa, e só aceita o resultado
se os dois baterem. Isso envia artista e título ao Deezer; use `--no-album-lookup` para desativar.

**Opção 2 – Fonte de Texto:** `python main.py --obs --text-file nowplaying.txt`, e no OBS
use Texto (GDI+/FreeType2) > "Ler de arquivo". O arquivo fica vazio quando pausado.

Endpoints: `/overlay`, `/api/now` (JSON), `/cover` (imagem). Use `--port` para trocar a porta.
O servidor escuta só em 127.0.0.1; se o OBS rodar em outra máquina, use `--host 0.0.0.0`.

## Próximos passos possíveis

- Letras sincronizadas (LRCLIB API)
- Identificação por áudio (fingerprint, ex.: `shazamio`) para mídia sem metadados
- Controles play/pause/próxima (SMTC `try_toggle_play_pause_async`, `playerctl play-pause`)
- Modo overlay transparente / integração com OBS
