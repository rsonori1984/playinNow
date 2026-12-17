import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

import version
from tools import bump_version

ROOT = Path(__file__).resolve().parent.parent


class VersionTests(unittest.TestCase):
    def test_version_is_semver(self) -> None:
        self.assertRegex(version.__version__, r"^\d+\.\d+\.\d+$")

    def test_changelog_documents_current_version(self) -> None:
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertRegex(changelog, rf"(?m)^## \[{re.escape(version.__version__)}\]")
        self.assertEqual(changelog.count("## [Não lançado]"), 1)


class BumpTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name)
        (self.root / "version.py").write_text('"""doc"""\n__version__ = "1.0.1"\nAPP_NAME = "x"\n', encoding="utf-8")
        (self.root / "CHANGELOG.md").write_text(
            "# H\n\n## [Não lançado]\n\n### Adicionado\n- coisa\n\n## [1.0.1]\nantiga\n", encoding="utf-8"
        )

    def test_bump_updates_version_and_changelog(self) -> None:
        old = bump_version.bump("1.1.0", self.root, today=date(2026, 12, 20))
        self.assertEqual(old, "1.0.1")
        self.assertEqual(bump_version.current_version(self.root), "1.1.0")
        text = (self.root / "version.py").read_text(encoding="utf-8")
        self.assertIn('APP_NAME = "x"', text)  # o resto do arquivo é preservado
        changelog = (self.root / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## [Não lançado]\n\n## [1.1.0] - 2026-12-20\n\n### Adicionado\n- coisa", changelog)
        self.assertIn("## [1.0.1]\nantiga", changelog)

    def test_rejects_invalid_or_not_greater_versions_without_touching_files(self) -> None:
        before = (self.root / "version.py").read_text(encoding="utf-8")
        for bad in ("1.1", "v1.1.0", "1.0.1", "1.0.0", "abc", "1.10.0.1"):
            with self.assertRaises(ValueError, msg=bad):
                bump_version.bump(bad, self.root)
        self.assertEqual((self.root / "version.py").read_text(encoding="utf-8"), before)
        self.assertEqual(bump_version.current_version(self.root), "1.0.1")

    def test_numeric_comparison_not_string(self) -> None:
        bump_version.bump("1.0.10", self.root, today=date(2026, 1, 1))
        bump_version.bump("1.1.0", self.root, today=date(2026, 1, 2))
        with self.assertRaises(ValueError):
            bump_version.bump("1.0.11", self.root)

    def test_missing_unreleased_section_fails_before_writing(self) -> None:
        (self.root / "CHANGELOG.md").write_text("# H\n\n## [1.0.1]\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            bump_version.bump("1.1.0", self.root)
        self.assertEqual(bump_version.current_version(self.root), "1.0.1")


if __name__ == "__main__":
    unittest.main()
