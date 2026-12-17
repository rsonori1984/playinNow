"""Atualiza a versão do app.

    python tools/bump_version.py 1.1.0

- grava a nova versão em version.py;
- no CHANGELOG.md, transforma a seção "Não lançado" na nova versão (com a data de hoje)
  e abre uma nova seção "Não lançado" vazia.
Depois: revise, faça commit, crie a tag (`git tag v1.1.0 && git push --tags`) e o CI gera os executáveis.
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
VERSION_LINE = re.compile(r'^__version__ = "(\d+\.\d+\.\d+)"$', re.MULTILINE)
UNRELEASED = "## [Não lançado]"


def _tuple(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in version.split("."))


def current_version(root: Path = ROOT) -> str:
    match = VERSION_LINE.search((root / "version.py").read_text(encoding="utf-8"))
    if not match:
        raise ValueError('version.py não tem uma linha __version__ = "X.Y.Z"')
    return match.group(1)


def bump(new: str, root: Path = ROOT, today: Optional[date] = None) -> str:
    """Aplica a nova versão e devolve a anterior. Lança ValueError se algo estiver errado."""
    if not SEMVER.match(new):
        raise ValueError(f"versão inválida: {new!r} (use X.Y.Z, por exemplo 1.1.0)")
    old = current_version(root)
    if _tuple(new) <= _tuple(old):
        raise ValueError(f"a nova versão ({new}) precisa ser maior que a atual ({old})")

    changelog_path = root / "CHANGELOG.md"
    changelog = changelog_path.read_text(encoding="utf-8")
    if changelog.count(UNRELEASED) != 1:
        raise ValueError(f'o CHANGELOG.md precisa ter exatamente uma seção "{UNRELEASED}"')

    version_path = root / "version.py"
    version_path.write_text(
        VERSION_LINE.sub(f'__version__ = "{new}"', version_path.read_text(encoding="utf-8")),
        encoding="utf-8",
    )
    stamp = (today or date.today()).isoformat()
    changelog_path.write_text(
        changelog.replace(UNRELEASED, f"{UNRELEASED}\n\n## [{new}] - {stamp}", 1), encoding="utf-8"
    )
    return old


def main() -> None:
    ap = argparse.ArgumentParser(description="Atualiza a versão do playinNow.")
    ap.add_argument("version", help="nova versão, no formato X.Y.Z")
    args = ap.parse_args()
    try:
        old = bump(args.version)
    except ValueError as e:
        print(f"erro: {e}", file=sys.stderr)
        sys.exit(2)
    print(f"{old} -> {args.version}")
    print("Próximos passos:")
    print("  1. revise version.py e CHANGELOG.md")
    print(f'  2. git commit -am "versão {args.version}"')
    print(f"  3. git tag v{args.version} && git push && git push --tags")


if __name__ == "__main__":
    main()
