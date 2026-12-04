"""Guard: Python sources never contain invisible or control characters written literally.

Editing tools can silently turn an escape such as backslash-u-2028 into the real
character. Every such character must be written as an escape instead. The
characters below are built with chr() so this file never contains them itself.
"""

import unicodedata
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
SCANNED_DIRECTORIES = ("src", "tests")
ALLOWED_CONTROLS = frozenset({chr(9), chr(10), chr(13)})
LINE_SEPARATORS = frozenset({chr(0x2028), chr(0x2029)})
FORBIDDEN_CATEGORIES = frozenset({"Cc", "Cf", "Cs"})


def _is_forbidden(character: str) -> bool:
    if character in ALLOWED_CONTROLS:
        return False
    return character in LINE_SEPARATORS or unicodedata.category(character) in FORBIDDEN_CATEGORIES


def find_invisible_characters(root: Path, directories: tuple[str, ...]) -> list[str]:
    """Return "file:line:column: U+XXXX" for every forbidden character under root."""
    findings: list[str] = []
    for directory in directories:
        for path in sorted((root / directory).rglob("*.py")):
            # surrogateescape turns undecodable bytes into lone surrogates (Cs), so they are reported too.
            text = path.read_bytes().decode("utf-8", errors="surrogateescape")
            # Split only on newline: str.splitlines() would also split on U+2028 and hide it.
            for line_number, line in enumerate(text.split(chr(10)), start=1):
                for column, character in enumerate(line, start=1):
                    if _is_forbidden(character):
                        relative = path.relative_to(root).as_posix()
                        findings.append(
                            f"{relative}:{line_number}:{column}: U+{ord(character):04X}"
                        )
    return findings


def test_guard_detects_every_forbidden_kind(tmp_path: Path) -> None:
    hostile = {
        "NUL": chr(0x00),
        "ESC": chr(0x1B),
        "DEL": chr(0x7F),
        "C1": chr(0x9B),
        "RLO": chr(0x202E),
        "ZWSP": chr(0x200B),
        "BOM": chr(0xFEFF),
        "LS": chr(0x2028),
        "PS": chr(0x2029),
    }
    package = tmp_path / "src"
    package.mkdir()
    body = "".join(f"{name} = 'a{character}b'{chr(10)}" for name, character in hostile.items())
    (package / "hostile.py").write_bytes(body.encode("utf-8") + b"bad = 'x\xffy'\n")

    findings = find_invisible_characters(tmp_path, ("src",))

    expected = [
        f"src/hostile.py:{line}:{len(name) + 6}: U+{ord(character):04X}"
        for line, (name, character) in enumerate(hostile.items(), start=1)
    ]
    expected.append(f"src/hostile.py:{len(hostile) + 1}:9: U+DCFF")
    assert findings == expected


def test_guard_allows_tabs_newlines_and_visible_unicode(tmp_path: Path) -> None:
    package = tmp_path / "src"
    package.mkdir()
    text = f"x = 'ñ é 🎮 游戏'{chr(9)}# ok{chr(13)}{chr(10)}y = 1{chr(10)}"
    (package / "fine.py").write_bytes(text.encode("utf-8"))

    assert find_invisible_characters(tmp_path, ("src",)) == []


def test_repository_sources_have_no_invisible_characters() -> None:
    findings = find_invisible_characters(REPO_ROOT, SCANNED_DIRECTORIES)
    assert not findings, "Invisible characters written literally:\n" + "\n".join(findings)
