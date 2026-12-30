"""Tests for Python stack upgrades: minecraft-launcher-lib 8.x, niquests, orjson, and Windows build modes."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class PythonStackUpgradesTest(unittest.TestCase):
    def test_requirements_has_modern_stack(self) -> None:
        req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertNotIn("minecraft-launcher-lib", req)
        self.assertIn("niquests>=", req)
        self.assertIn("orjson>=", req)
        self.assertNotIn("minecraft-launcher-lib>=6.5,<7.0", req)

    def test_fast_json_roundtrip(self) -> None:
        from launcher import fast_json

        self.assertIn(fast_json.JSON_BACKEND, ("orjson", "stdlib"))
        sample = {"name": "AstrenClient", "arabic": "أسترن", "nested": [1, 2, {"ok": True}]}
        raw = fast_json.dumps(sample, indent=True)
        self.assertEqual(fast_json.loads(raw), sample)
        self.assertEqual(fast_json.loads(raw.encode("utf-8")), sample)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "test.json"
            fast_json.dump_file(p, sample)
            self.assertEqual(fast_json.load_file(p), sample)

    def test_http_client_session_creation(self) -> None:
        from launcher import http_client

        self.assertIn(http_client.HTTP_BACKEND, ("niquests", "requests"))
        sess = http_client.create_session(headers={"X-Astren-Test": "1"})
        try:
            self.assertEqual(sess.headers.get("X-Astren-Test"), "1")
        finally:
            sess.close()

    def test_build_exe_supports_onedir_default_and_nuitka(self) -> None:
        ps1 = (ROOT / "build_exe.ps1").read_text(encoding="utf-8")
        self.assertIn("[switch]$OneFile", ps1)
        self.assertIn("[switch]$Nuitka", ps1)
        self.assertIn("ASTREN_WIN_ONEDIR", ps1)
        self.assertIn("niquests", ps1)
        self.assertIn("orjson", ps1)


if __name__ == "__main__":
    unittest.main()
