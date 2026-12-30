"""Static regression tests for Windows .bat and .ps1 build/launch scripts."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BAT_FILES = sorted(ROOT.glob("*.bat"))
PS1_FILES = sorted(ROOT.glob("*.ps1"))


class WindowsScriptsSyntaxTests(unittest.TestCase):
    def test_expected_windows_scripts_exist(self) -> None:
        names = {p.name for p in BAT_FILES + PS1_FILES}
        self.assertIn("build_rust_core.bat", names)
        self.assertIn("START-HERE.bat", names)
        self.assertIn("build_exe.ps1", names)

    def test_bat_no_nested_parens_inside_for_f_backticks(self) -> None:
        """Prevent cmd.exe '. was unexpected at this time.' from parens inside for /f (`...`)."""
        pattern = re.compile(r"for\s+/f\b.*?\bin\s*\(`([^`]+)`\)", re.IGNORECASE)
        for path in BAT_FILES:
            text = path.read_text(encoding="utf-8")
            for lineno, line in enumerate(text.splitlines(), 1):
                m = pattern.search(line)
                if m:
                    inner = m.group(1)
                    self.assertNotIn(
                        ")",
                        inner,
                        f"{path.name}:{lineno} has ')' inside for /f backticks which breaks cmd.exe",
                    )

    def test_bat_all_goto_labels_exist(self) -> None:
        """Every 'goto :label' in a .bat file must have a matching ':label' definition."""
        for path in BAT_FILES:
            text = path.read_text(encoding="utf-8")
            defined = {
                m.group(1).lower()
                for m in re.finditer(r"^\s*:([A-Za-z0-9_.-]+)\b", text, re.MULTILINE)
            }
            defined.add("eof")
            for lineno, line in enumerate(text.splitlines(), 1):
                stripped = line.strip()
                if stripped.upper().startswith("REM ") or stripped.startswith("::"):
                    continue
                for m in re.finditer(r"\bgoto\s+:?([A-Za-z0-9_.-]+)\b", stripped, re.IGNORECASE):
                    target = m.group(1).lower()
                    self.assertIn(
                        target,
                        defined,
                        f"{path.name}:{lineno} jumps to undefined label ':{m.group(1)}'",
                    )

    def test_bat_uses_crlf_line_endings(self) -> None:
        """Windows cmd.exe goto parser requires CRLF line endings for reliability."""
        for path in BAT_FILES:
            raw = path.read_bytes()
            self.assertNotIn(
                b"\n",
                raw.replace(b"\r\n", b""),
                f"{path.name} contains bare LF line endings; use CRLF for cmd.exe",
            )

    def test_build_exe_ps1_contracts(self) -> None:
        ps1 = (ROOT / "build_exe.ps1").read_text(encoding="utf-8")
        self.assertEqual(ps1.count("{"), ps1.count("}"), "Unbalanced braces in build_exe.ps1")
        self.assertEqual(ps1.count("("), ps1.count(")"), "Unbalanced parentheses in build_exe.ps1")
        self.assertIn("build_rust_core.bat", ps1)
        self.assertIn("ASTREN_WIN_ONEDIR", ps1)
        self.assertIn("dist\\AstrenClient\\AstrenClient.exe", ps1)
        self.assertIn("dist\\AstrenClient.exe", ps1)
        self.assertIn("PyInstaller", ps1)


if __name__ == "__main__":
    unittest.main()
