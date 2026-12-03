"""Tests unitaires de l'accès documentaire sécurisé (Agent_IA Windows)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

_AGENT_DIR = Path(__file__).resolve().parent.parent
if str(_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(_AGENT_DIR))

from document_access import (  # noqa: E402
    list_dir_safe,
    read_document_safe,
    write_document_safe,
)


class DocumentAccessTests(unittest.TestCase):
    def test_list_dir_safe_ignores_office_temp_and_sorts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "sub").mkdir()
            (root / "sub" / "notes.txt").write_text("hello", encoding="utf-8")
            (root / "cv.md").write_text("# CV Laura", encoding="utf-8")
            (root / "~$cv.docx").write_text("lock", encoding="utf-8")
            (root / "desktop.ini").write_text("ini", encoding="utf-8")

            res = list_dir_safe(root, max_depth=2)
            self.assertTrue(res["ok"])
            names = [e["name"] for e in res["entries"]]
            self.assertIn("sub", names)
            self.assertIn("notes.txt", names)
            self.assertIn("cv.md", names)
            self.assertNotIn("~$cv.docx", names)
            self.assertNotIn("desktop.ini", names)

    def test_write_and_read_docx_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            docx_path = Path(td) / "CV_Laura.docx"
            md = "# Laura Dupont\n\n## Expériences\n- **Chef de projet** (2023-2026)\n- Coordination équipe\n"
            w = write_document_safe(docx_path, md)
            self.assertTrue(w["ok"])
            self.assertEqual(w["format"], "docx")
            self.assertGreater(w["bytes"], 200)

            r = read_document_safe(docx_path)
            self.assertTrue(r["ok"])
            self.assertEqual(r["format"], "docx")
            self.assertIn("Laura Dupont", r["content"])
            self.assertIn("Chef de projet", r["content"])
            self.assertIn("Coordination équipe", r["content"])

    def test_write_rejects_executable_extensions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            for bad in ("script.ps1", "run.bat", "evil.exe", "hook.cmd", "macro.vbs"):
                res = write_document_safe(Path(td) / bad, "echo test")
                self.assertFalse(res["ok"], msg=f"Devrait refuser {bad}")
                self.assertEqual(res["outcome"], "forbidden_extension")

    def test_read_text_and_rtf_and_image_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            txt = root / "info.txt"
            txt.write_text("Expérience : 5 ans en marketing digital", encoding="utf-8")
            r_txt = read_document_safe(txt)
            self.assertTrue(r_txt["ok"])
            self.assertIn("marketing digital", r_txt["content"])

            rtf = root / "lettre.rtf"
            rtf.write_text(r"{\rtf1\ansi Bonjour Laura\par Voici le CV.}", encoding="utf-8")
            r_rtf = read_document_safe(rtf)
            self.assertTrue(r_rtf["ok"])
            self.assertIn("Bonjour Laura", r_rtf["content"])

            img = root / "photo.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n1234")
            r_img = read_document_safe(img)
            self.assertTrue(r_img["ok"])
            self.assertEqual(r_img["format"], "image")


if __name__ == "__main__":
    unittest.main()
