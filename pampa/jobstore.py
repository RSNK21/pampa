"""On-disk job store: book metadata, one JSON file per finished page, and on-demand exports.

Saving every page as it completes means a Word file can be built at any time (mid-run, after an
interrupted run, or after the user corrects a page by hand), not only when the whole book finishes.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Optional

META_NAME = "job.json"
PAGES_DIR = "pages"
LIVE_EXPORT_DIR = "live"
_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_]{1,40}$")


def valid_job_id(job_id: str) -> bool:
    return bool(_JOB_ID_RE.match(job_id or ""))


def _atomic_write_json(path: Path, data: Dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp_", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_meta(work_dir: Path) -> Dict[str, object]:
    try:
        return json.loads((work_dir / META_NAME).read_text(encoding="utf-8"))
    except Exception:
        return {}


def update_meta(work_dir: Path, **fields: object) -> Dict[str, object]:
    meta = read_meta(work_dir)
    meta.update(fields)
    meta["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _atomic_write_json(work_dir / META_NAME, meta)
    return meta


def save_page(work_dir: Path, page: Dict[str, object]) -> None:
    n = int(page["page"])  # type: ignore[arg-type]
    _atomic_write_json(work_dir / PAGES_DIR / f"page_{n:04d}.json", page)


def load_pages(work_dir: Path) -> List[Dict[str, object]]:
    out: List[Dict[str, object]] = []
    for f in sorted((work_dir / PAGES_DIR).glob("page_*.json")):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            continue
    out.sort(key=lambda p: int(p.get("page", 0)))  # type: ignore[arg-type]
    return out


def update_page_text(work_dir: Path, page_number: int, text: str) -> Dict[str, object]:
    path = work_dir / PAGES_DIR / f"page_{page_number:04d}.json"
    page = json.loads(path.read_text(encoding="utf-8"))
    if "machine_text" not in page:
        page["machine_text"] = page.get("cleaned_text", "")
    page["cleaned_text"] = text
    page["edited"] = text != page.get("machine_text", "")
    page["edited_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _atomic_write_json(path, page)
    return page


def safe_file_stem(title: str, fallback: str = "pampa_book") -> str:
    """A Windows-safe file name that keeps Kannada letters."""
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title or "")
    stem = re.sub(r"\s+", " ", stem).strip(" .")
    return (stem[:80].strip() or fallback)


def job_summary(work_dir: Path, running: bool = False) -> Dict[str, object]:
    meta = read_meta(work_dir)
    pages_done = len(list((work_dir / PAGES_DIR).glob("page_*.json")))
    status = str(meta.get("status", "unknown"))
    if status == "running" and not running:
        status = "stopped"
    edited = 0
    for f in (work_dir / PAGES_DIR).glob("page_*.json"):
        try:
            if json.loads(f.read_text(encoding="utf-8")).get("edited"):
                edited += 1
        except Exception:
            pass
    created = meta.get("created") or time.strftime(
        "%Y-%m-%dT%H:%M:%S", time.localtime(work_dir.stat().st_mtime)
    )
    return {
        "job_id": work_dir.name,
        "title": meta.get("book_title") or "(untitled)",
        "author": meta.get("book_author", ""),
        "source_name": meta.get("source_name", ""),
        "created": created,
        "status": status,
        "pages_done": pages_done,
        "total_pages": meta.get("total_pages") or pages_done,
        "edited_pages": edited,
        "ocr_backend": meta.get("ocr_backend", ""),
        "proofread_backend": meta.get("proofread_backend", ""),
        "has_final": (work_dir / "exports" / "pampa_revived_book.docx").exists(),
    }


def build_export(work_dir: Path, fmt: str) -> Path:
    """Rebuild a docx/md/txt from the saved pages (including the user's corrections)."""
    from pampa.dictionary import RareWordHit, merge_glossary_hits
    from pampa.exporters import BookPageData, export_docx, export_markdown, export_plain_text
    from pampa.scanner import ExtractedPortrait

    meta = read_meta(work_dir)
    saved = load_pages(work_dir)
    if not saved:
        raise FileNotFoundError("No finished pages yet.")

    pages: List[BookPageData] = []
    all_hits: List[RareWordHit] = []
    for p in saved:
        n = int(p["page"])  # type: ignore[arg-type]
        portraits = []
        for pt in p.get("portraits", []) or []:  # type: ignore[union-attr]
            fp = work_dir / "portraits" / str(pt.get("file", ""))
            if fp.exists():
                portraits.append(
                    ExtractedPortrait(
                        page_number=n,
                        index=int(pt.get("index", 1)),
                        file_path=fp,
                        bbox=(0, 0, int(pt.get("width", 0)), int(pt.get("height", 0))),
                        width=int(pt.get("width", 0)),
                        height=int(pt.get("height", 0)),
                        caption_hint=str(pt.get("caption", "")),
                    )
                )
        hits = []
        for w in p.get("rare_words", []) or []:  # type: ignore[union-attr]
            hits.append(
                RareWordHit(
                    word=str(w.get("word", "")),
                    headword=str(w.get("headword", "")),
                    transliteration=str(w.get("transliteration", "")),
                    meaning=str(w.get("meaning", "")),
                    source=str(w.get("source", "")),
                    pos=str(w.get("pos", "")),
                    is_archaic=bool(w.get("is_archaic", False)),
                    archaic_chars=list(w.get("archaic_chars", []) or []),
                    pages=[n],
                )
            )
        all_hits.extend(hits)
        pages.append(
            BookPageData(
                page_number=n,
                text=str(p.get("cleaned_text", "")),
                portraits=portraits,
                rare_words=hits,
                proofread=None,  # type: ignore[arg-type]
            )
        )

    glossary = merge_glossary_hits(all_hits)
    title = str(meta.get("book_title") or "ಪುನರುಜ್ಜೀವಿತ ಕನ್ನಡ ಗ್ರಂಥ")
    author = str(meta.get("book_author") or "")
    numerals = bool(meta.get("kannada_numerals", True))
    glossary_on = bool(meta.get("include_glossary", True))
    out_dir = work_dir / "exports" / LIVE_EXPORT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"book.{fmt}"

    if fmt == "docx":
        return export_docx(
            pages=pages,
            glossary=glossary,
            book_title=title,
            book_author=author,
            trim_size=str(meta.get("trim_size") or "6x9"),
            kannada_font=str(meta.get("kannada_font") or "Noto Serif Kannada"),
            kannada_numerals=numerals,
            include_glossary=glossary_on,
            out_docx_path=out,
        )
    if fmt == "md":
        return export_markdown(
            pages=pages,
            glossary=glossary,
            book_title=title,
            book_author=author,
            kannada_numerals=numerals,
            include_glossary=glossary_on,
            out_md_path=out,
        )
    if fmt == "txt":
        return export_plain_text(
            pages=pages,
            glossary=glossary,
            book_title=title,
            kannada_numerals=numerals,
            include_glossary=glossary_on,
            out_txt_path=out,
        )
    raise ValueError(f"Unsupported format: {fmt}")


def find_job_dir(jobs_dir: Path, job_id: str) -> Optional[Path]:
    if not valid_job_id(job_id):
        return None
    d = jobs_dir / job_id
    return d if d.is_dir() else None
