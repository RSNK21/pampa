"""End-to-end automated verification tests for Pampa (ಪಂಪ)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pampa.config import DEFAULT_DICT_PATH, PipelineConfig
from pampa.dictionary import KannadaDictionary
from pampa.pipeline import run_book_pipeline
from pampa.sample_generator import create_sample_vintage_pdf
from scripts.build_dictionary import build_database


class TestPampaPipeline(unittest.TestCase):
    def test_end_to_end_revival_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            db_path = tmp_dir / "test_dict.sqlite"
            stats = build_database(db_path=db_path, reset=True)
            self.assertGreaterEqual(stats["entries"], 90)
            self.assertGreaterEqual(stats["archaic"], 50)

            # Verify dictionary lookup & Kannada suffix stemming
            kd = KannadaDictionary(db_path)
            hit = kd.lookup_with_stemming("ಪೊೞಲ್ಗಳಲ್ಲಿ")
            self.assertIsNotNone(hit)
            self.assertEqual(hit["headword"], "ಪೊೞಲ್")
            kd.close()

            # Generate synthetic faded, skewed 1908 Kannada scan PDF with portrait
            sample_pdf = create_sample_vintage_pdf(tmp_dir / "sample_1908.pdf")
            self.assertTrue(sample_pdf.exists())

            cfg = PipelineConfig(
                dpi=200,
                ocr_backend="demo",
                proofread_backend="rules",
                dict_path=db_path,
                book_title="ಪೞೆಗನ್ನಡ ಕಾವ್ಯ ಸಂಗ್ರಹ (೧೯೦೮)",
                book_author="ಮೈಸೂರು ಪ್ರಾಚ್ಯವಿದ್ಯಾ ಸಂಶೋಧನಾಲಯ",
                trim_size="6x9",
                kannada_font="Noto Serif Kannada",
            )

            events = []
            res = run_book_pipeline(
                pdf_path=sample_pdf,
                work_dir=tmp_dir / "job_out",
                config=cfg,
                job_id="test01",
                emit=events.append,
            )

            # 1. Verify pages & portraits extracted
            self.assertEqual(len(res.pages), 2)
            total_portraits = sum(len(p.portraits) for p in res.pages)
            self.assertGreaterEqual(total_portraits, 1, "Expected vintage portrait extraction on page 1")

            # 2. Verify archaic ಱ/ೞ preserved and OCR word-splits fixed with diff audit
            p1 = res.pages[0]
            self.assertIn("ಱ", p1.text)
            self.assertIn("ೞ", p1.text)
            self.assertIn("ವಾಙ್ಮಯದ", p1.text)
            self.assertGreater(len(p1.proofread.changes), 0)

            # 3. Verify Live Rare Word Spotlight & merged glossary
            self.assertGreaterEqual(len(res.glossary), 10)
            glossary_headwords = {g.headword for g in res.glossary}
            self.assertIn("ಪೊೞಲ್", glossary_headwords)
            self.assertIn("ನಱುಗಂಪು", glossary_headwords)

            # 4. Verify all one-click exports exist & contain glossary/clickable links
            self.assertTrue(res.exports.tex_path.exists())
            tex_src = res.exports.tex_path.read_text(encoding="utf-8")
            self.assertIn(r"\hyperlink{", tex_src)
            self.assertIn("ಹಳಗನ್ನಡ ಮತ್ತು ಅಪರೂಪದ ಪದಕೋಶ", tex_src)

            self.assertTrue(res.exports.docx_path.exists())
            self.assertGreater(res.exports.docx_path.stat().st_size, 5000)

            self.assertTrue(res.exports.md_path.exists())
            self.assertIn("ಪೊೞಲ್", res.exports.md_path.read_text(encoding="utf-8"))

            self.assertTrue(res.exports.txt_path.exists())
            self.assertTrue(res.exports.audit_json_path.exists())
            audit_data = json.loads(res.exports.audit_json_path.read_text(encoding="utf-8"))
            self.assertGreater(audit_data["total_edits"], 0)

            # 5. Verify LuaLaTeX compiled cleanly when lualatex is available
            print(f"PDF compiled: {res.exports.pdf_compiled} ({res.exports.pdf_log_excerpt[:120]})")
            if res.exports.pdf_compiled:
                self.assertIsNotNone(res.exports.pdf_path)
                self.assertTrue(res.exports.pdf_path.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
