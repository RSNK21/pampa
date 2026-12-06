"""Offline Kannada Dictionary (Alar + Kittel 1894 + Wiktionary) & Live Rare Word Spotlight."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

# Archaic Halegannada / Nadugannada Unicode characters
ARCHAIC_KANNADA_CHARS = {
    "\u0cb1": "ಱ (śakaṭarēpha / archaic ṟa)",
    "\u0cde": "ೞ (kuḷa-kṣaḷa / archaic ḻa)",
    "\u0cbd": "ಽ (avagraha)",
    "\u0cf1": "ೱ (jihvāmūlīya)",
    "\u0cf2": "ೲ (upadhmānīya)",
}

# Common modern Kannada words excluded from the Rare Word Spotlight
COMMON_KANNADA_STOPWORDS: Set[str] = {
    "ಮತ್ತು", "ಅಥವಾ", "ಆದರೆ", "ಎಂದು", "ಇದು", "ಅದು", "ಅವರು", "ಇವರು", "ನಾನು", "ನೀವು",
    "ನಾವು", "ಅವನು", "ಅವಳು", "ಈ", "ಆ", "ಒಂದು", "ಎರಡು", "ಮೂರು", "ನಾಲ್ಕು", "ಐದು",
    "ಹಾಗೂ", "ಬಗ್ಗೆ", "ಮೇಲೆ", "ಕೆಳಗೆ", "ಒಳಗೆ", "ಹೊರಗೆ", "ಮುಂದೆ", "ಹಿಂದೆ", "ಇಲ್ಲಿ",
    "ಅಲ್ಲಿ", "ಎಲ್ಲಿ", "ಹೇಗೆ", "ಏಕೆ", "ಯಾರು", "ಯಾವ", "ಎಲ್ಲಾ", "ಕೆಲವು", "ಬಹಳ", "ತುಂಬಾ",
    "ಕೂಡ", "ಮಾತ್ರ", "ತನ್ನ", "ನನ್ನ", "ನಿನ್ನ", "ಅವರ", "ಇವರ", "ನಮ್ಮ", "ನಿಮ್ಮ", "ಆಗ",
    "ಈಗ", "ಮತ್ತೆ", "ಇನ್ನೂ", "ಹಾಗೆ", "ಹೀಗೆ", "ಬಂದ", "ಹೋದ", "ಮಾಡಿದ", "ಹೇಳಿದ", "ಇದೆ",
    "ಇದ್ದಾರೆ", "ಇತ್ತು", "ಇಲ್ಲ", "ಅಲ್ಲ", "ಆಗಿ", "ಆಗಿದೆ", "ಆಗುತ್ತದೆ", "ಬೇಕು", "ಬೇಡ",
    "ಕನ್ನಡ", "ಪುಸ್ತಕ", "ಪುಟ", "ಅಧ್ಯಾಯ", "ಭಾಗ", "ಶ್ರೀ", "ಡಾ", "ಪ್ರೊ", "ಸಂಖ್ಯೆ",
    "ವರ್ಷ", "ದಿನ", "ಕಾಲ", "ಸಮಯ", "ಜನ", "ಮನೆ", "ಊರು", "ದೇಶ", "ರಾಜ್ಯ", "ಭಾಷೆ",
}

# Kannada inflectional suffixes (longest first) for lemma lookup
KANNADA_SUFFIXES: Tuple[str, ...] = (
    "ಗಳಿಂದ", "ಗಳಲ್ಲಿ", "ಗಳಿಗೂ", "ಗಳನ್ನು", "ಗಳಿಗೆ", "ಗಳ", "ಗಳು",
    "ಯನ್ನು", "ವನ್ನು", "ಅನ್ನು", "ಯಿಂದ", "ದಿಂದ", "ಇಂದ", "ಯಲ್ಲಿ", "ದಲ್ಲಿ", "ಅಲ್ಲಿ",
    "ಯೊಳ್", "ದೊಳ್", "ಒಳ್", "ಯೊಳಗೆ", "ದೊಳಗೆ", "ಒಳಗೆ",
    "ಯಿಗೆ", "ನಿಗೆ", "ರಿಗೆ", "ಗೆ", "ಕ್ಕೆ",
    "ಯೂ", "ವೂ", "ನೂ", "ದೂ", "ಗಳೂ",
    "ದ", "ಯ", "ನ", "ರ", "ವು", "ಯು", "ನು", "ರು", "ಉ", "ಎ", "ಆ", "ಓ",
)

KANNADA_WORD_RE = re.compile(r"[\u0C80-\u0CFF]+")


@dataclass
class RareWordHit:
    """A rare or archaic Kannada word surfaced by the Live Rare Word Spotlight."""

    word: str
    headword: str
    transliteration: str
    meaning: str
    source: str
    pos: str = ""
    is_archaic: bool = False
    archaic_chars: List[str] = field(default_factory=list)
    pages: List[int] = field(default_factory=list)


class KannadaDictionary:
    """Fast local SQLite + FTS5 Kannada lexicon supporting Alar, Kittel (1894), and Wiktionary."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._conn: Optional[sqlite3.Connection] = None

    def _connect(self) -> sqlite3.Connection:
        if self._conn is None:
            if not self.db_path.exists():
                raise FileNotFoundError(
                    f"Offline Kannada dictionary not found at {self.db_path}. "
                    "Run `python scripts/build_dictionary.py` to build it."
                )
            self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def stats(self) -> Dict[str, int]:
        """Return total entries, headwords, and archaic entries in the local SQLite DB."""
        if not self.db_path.exists():
            return {"entries": 0, "headwords": 0, "archaic": 0, "size_mb": 0}
        conn = self._connect()
        cur = conn.cursor()
        entries = cur.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
        headwords = cur.execute("SELECT COUNT(DISTINCT headword) FROM entries").fetchone()[0]
        archaic = cur.execute("SELECT COUNT(*) FROM entries WHERE is_archaic = 1").fetchone()[0]
        size_mb = round(self.db_path.stat().st_size / (1024 * 1024), 2)
        return {
            "entries": int(entries),
            "headwords": int(headwords),
            "archaic": int(archaic),
            "size_mb": size_mb,
        }

    def lookup_exact(self, word: str) -> Optional[sqlite3.Row]:
        """Look up an exact headword, preferring archaic/Kittel/Alar entries."""
        conn = self._connect()
        cur = conn.cursor()
        row = cur.execute(
            """
            SELECT headword, transliteration, meaning, pos, source, is_archaic, rarity_score
            FROM entries
            WHERE headword = ?
            ORDER BY is_archaic DESC, rarity_score DESC
            LIMIT 1
            """,
            (word,),
        ).fetchone()
        return row

    def lookup_with_stemming(self, token: str) -> Optional[sqlite3.Row]:
        """Try exact lookup, then strip common Kannada case/plural suffixes."""
        row = self.lookup_exact(token)
        if row is not None:
            return row

        for suffix in KANNADA_SUFFIXES:
            if token.endswith(suffix) and len(token) - len(suffix) >= 2:
                stem = token[: -len(suffix)]
                for cand in (stem, stem + "ು", stem + "ಅ", stem + "್"):
                    row = self.lookup_exact(cand)
                    if row is not None:
                        return row
        return None

    def search(self, query: str, limit: int = 20) -> List[Dict[str, object]]:
        """Full-text or prefix search across Kannada headwords and English definitions."""
        if not self.db_path.exists() or not query.strip():
            return []
        conn = self._connect()
        q = query.strip()
        rows = conn.execute(
            """
            SELECT headword, transliteration, meaning, pos, source, is_archaic, rarity_score
            FROM entries
            WHERE headword LIKE ? OR meaning LIKE ?
            ORDER BY is_archaic DESC, rarity_score DESC
            LIMIT ?
            """,
            (f"{q}%", f"%{q}%", limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def spotlight_page(
        self,
        text: str,
        page_number: int,
        max_hits: int = 12,
    ) -> List[RareWordHit]:
        """Extract archaic & rare Kannada words from a page for Live Rare Word Spotlight."""
        tokens = KANNADA_WORD_RE.findall(text)
        seen_headwords: Set[str] = set()
        scored_hits: List[Tuple[int, RareWordHit]] = []

        for tok in tokens:
            if len(tok) < 2 or tok in COMMON_KANNADA_STOPWORDS:
                continue

            archaic_found = [ch for ch in ARCHAIC_KANNADA_CHARS if ch in tok]
            row = self.lookup_with_stemming(tok) if self.db_path.exists() else None

            if row is not None:
                hw = str(row["headword"])
                if hw in seen_headwords:
                    continue
                is_arch = bool(row["is_archaic"]) or bool(archaic_found)
                rarity = int(row["rarity_score"] or 0)

                # Surface words that are archaic, carry ಱ/ೞ, or have high literary rarity
                if is_arch or rarity >= 65:
                    seen_headwords.add(hw)
                    hit = RareWordHit(
                        word=tok,
                        headword=hw,
                        transliteration=str(row["transliteration"] or ""),
                        meaning=str(row["meaning"] or ""),
                        source=str(row["source"] or "Alar/Kittel"),
                        pos=str(row["pos"] or ""),
                        is_archaic=is_arch,
                        archaic_chars=archaic_found,
                        pages=[page_number],
                    )
                    priority = rarity + (100 if archaic_found else 0) + (50 if is_arch else 0)
                    scored_hits.append((priority, hit))
            elif archaic_found:
                # Even if an archaic Halegannada inflected form isn't in DB yet, still spotlight it!
                if tok not in seen_headwords:
                    seen_headwords.add(tok)
                    notes = ", ".join(ARCHAIC_KANNADA_CHARS[c] for c in archaic_found)
                    hit = RareWordHit(
                        word=tok,
                        headword=tok,
                        transliteration="",
                        meaning=f"ಹಳಗನ್ನಡ/ಅಪರೂಪದ ಪ್ರಯೋಗ (contains archaic script: {notes})",
                        source="Halegannada Script Detector",
                        pos="archaic",
                        is_archaic=True,
                        archaic_chars=archaic_found,
                        pages=[page_number],
                    )
                    scored_hits.append((120, hit))

        scored_hits.sort(key=lambda x: x[0], reverse=True)
        return [h for _, h in scored_hits[:max_hits]]


def merge_glossary_hits(all_page_hits: List[RareWordHit]) -> List[RareWordHit]:
    """Merge per-page rare word hits into a deduplicated, alphabetically sorted book glossary."""
    merged: Dict[str, RareWordHit] = {}
    for hit in all_page_hits:
        key = hit.headword
        if key not in merged:
            merged[key] = RareWordHit(
                word=hit.word,
                headword=hit.headword,
                transliteration=hit.transliteration,
                meaning=hit.meaning,
                source=hit.source,
                pos=hit.pos,
                is_archaic=hit.is_archaic,
                archaic_chars=list(hit.archaic_chars),
                pages=sorted(set(hit.pages)),
            )
        else:
            existing = merged[key]
            existing.pages = sorted(set(existing.pages).union(hit.pages))
            if not existing.meaning and hit.meaning:
                existing.meaning = hit.meaning
    return sorted(merged.values(), key=lambda h: h.headword)
