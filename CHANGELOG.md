# Histórico de versões

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).
As versões seguem [SemVer](https://semver.org/lang/pt-BR/): `MAJOR.MINOR.PATCH`
(correção = PATCH, recurso novo = MINOR, mudança que quebra o uso anterior = MAJOR).

Ao lançar, rode `python tools/bump_version.py <nova versão>`: ele atualiza `version.py` e transforma
a seção "Não lançado" na nova versão.

## [Não lançado]

## [1.2.1] - 2026-12-23

- correção de performance ao app do deezer falhar em comunicação com api do windows

## [1.2.0] - 2026-12-17

## Adicionado
- Adicionado opção de minimizar à bandeja

## [1.1.0] - 2026-12-17

### Adicionado
- Botão "Atualizar capa e cores" (menu da janela e painel do modo OBS): relê a capa, o álbum e recarrega o overlay.
- "Sempre no topo" agora é lembrado entre aberturas e começa desligado.
- Número da versão no app (diálogo inicial, painel do OBS e menu da janela), em `--version` e nas propriedades do `.exe` do Windows.

### Corrigido
- Capa e cores que não atualizavam quando a capa chegava depois do título.
- Capa da faixa anterior que permanecia no Windows até reiniciar o app.
- Capa e álbum guardados agora são descartados a cada troca de faixa.

## [1.0.1]

Versão atual. Preencha aqui as notas desta versão.
