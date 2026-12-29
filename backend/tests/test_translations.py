"""The English catalogue covers the Korean messages the interface can show."""

import ast
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "backend" / "app"
CATALOGUE = ROOT / "frontend" / "src" / "locales" / "en.backend.json"
KOREAN = re.compile("[가-힣]")

# Bench reports are Korean documents, and the installer runs before the interface.
NOT_SHOWN = {
    "avionics/__main__.py",
    "avionics/comparison.py",
    "avionics/report.py",
    "radio/report.py",
    "windows_runtime.py",
}
# Search aliases, and default part names that become part of the user's design.
DATA = {
    "net|신호",
    "유니스트길",
    "울산과학기술원",
    "유니스트",
    "동체 {0}",
    "보트테일",
    "트랜지션 {0}",
    "노즈콘",
    "핀 세트 {0}",
    "OneDrive/문서",
}


def korean_messages(path: Path) -> set[str]:
    """Return Korean strings, with f-string values numbered as placeholders."""
    tree = ast.parse(path.read_text("utf-8"))
    skipped = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            skipped.update(map(id, node.values))
        elif isinstance(node, ast.Expr):  # Docstrings.
            skipped.add(id(node.value))
    found = set()
    for node in ast.walk(tree):
        if id(node) in skipped:
            continue
        if isinstance(node, ast.JoinedStr):
            text, count = "", 0
            for value in node.values:
                if isinstance(value, ast.Constant):
                    text += value.value
                else:
                    text += f"{{{count}}}"
                    count += 1
            found.add(text)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.add(node.value)
    return {text for text in found if KOREAN.search(text)}


class TranslationTests(unittest.TestCase):
    def test_every_shown_message_has_an_english_translation(self) -> None:
        catalogue = json.loads(CATALOGUE.read_text("utf-8"))
        messages = {
            message
            for path in APP.rglob("*.py")
            if path.relative_to(APP).as_posix() not in NOT_SHOWN
            for message in korean_messages(path)
        }
        self.assertEqual(messages - DATA - catalogue.keys(), set())
        self.assertEqual(catalogue.keys() - messages, set(), "unused")
        for source, english in catalogue.items():
            with self.subTest(source):
                self.assertCountEqual(
                    re.findall(r"\{\d+\}", source), re.findall(r"\{\d+\}", english)
                )
                self.assertIsNone(KOREAN.search(english))


if __name__ == "__main__":
    unittest.main()
