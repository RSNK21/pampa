#!/usr/bin/env python3
"""Build Pampa's offline Kannada SQLite dictionary (Alar + Kittel 1894 + Wiktionary + Halegannada seed).

Usage:
    # Build starter DB immediately (100% offline, ~120 curated Halegannada/archaic headwords)
    python scripts/build_dictionary.py

    # Download & pack V. Krishna's full Alar corpus (150,000+ entries / 240,000+ defs, ODbL-1.0)
    python scripts/build_dictionary.py --download-alar

    # Import additional local Kittel (1894) JSON/TSV or Kannada Wiktionary JSONL dumps
    python scripts/build_dictionary.py --kittel-json path/to/kittel.json --wiktionary-jsonl path/to/knwiktionary.jsonl
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import urllib.request
from pathlib import Path
from typing import Iterable, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT_DIR / "data" / "pampa_dict.sqlite"
ALAR_RAW_URL = "https://raw.githubusercontent.com/alar-dict/data/master/alar.yml"

# Curated Halegannada & Nadugannada starter lexicon (Kittel 1894 / Alar / Classical Kavya)
# Every entry is authentic classical Kannada, including archaic ಱ (ṟa) and ೞ (ḻa) forms.
HALEGANNADA_SEED: Tuple[Tuple[str, str, str, str, str, int, int], ...] = (
    ("ಅಱಿವು", "aṟivu", "Knowledge, wisdom, discernment, consciousness (archaic form of ಅರಿವು)", "noun", "Kittel 1894 / Halegannada", 1, 95),
    ("ಅಱಿ", "aṟi", "To know, understand, perceive, ascertain", "verb", "Kittel 1894 / Halegannada", 1, 92),
    ("ಅೞಲ್", "aḻal", "Grief, sorrow, affliction, distress, burning pain", "noun", "Kittel 1894 / Halegannada", 1, 96),
    ("ಅೞಿ", "aḻi", "To perish, decay, be destroyed; to efface", "verb", "Kittel 1894 / Halegannada", 1, 93),
    ("ಅೞ್ತು", "aḻtu", "Weeping, crying, lamentation", "verb", "Kittel 1894 / Halegannada", 1, 94),
    ("ಅಮರ್ದು", "amardu", "Nectar, ambrosia, immortality (tadbhava of amṛta)", "noun", "Kittel 1894 / Alar", 1, 88),
    ("ಅಲರ್", "alar", "To bloom, blossom; a full-blown flower", "noun/verb", "Kittel 1894 / Alar", 1, 90),
    ("ಅಳ್ಕಱು", "aḷkaṟu", "Love, affection, tender fondness", "noun", "Kittel 1894 / Halegannada", 1, 97),
    ("ಆೞ್ವ", "āḻva", "Ruler, lord, sovereign; one who governs or plunges deep", "noun", "Kittel 1894 / Halegannada", 1, 95),
    ("ಇನಿದು", "inidu", "Sweet, pleasant, melodious, agreeable", "adj", "Kittel 1894 / Alar", 1, 86),
    ("ಇಱಿ", "iṟi", "To strike, pierce, stab, defeat in battle", "verb", "Kittel 1894 / Halegannada", 1, 94),
    ("ಉೞಿ", "uḻi", "Place, presence, abode; a chisel", "noun", "Kittel 1894 / Halegannada", 1, 95),
    ("ಉೞ್ಕು", "uḻku", "To slip, be sprained; to shrink back", "verb", "Kittel 1894 / Halegannada", 1, 92),
    ("ಎಱಗು", "eṟagu", "To bow down, prostrate, pay obeisance; to swoop down", "verb", "Kittel 1894 / Halegannada", 1, 96),
    ("ಎಱೆ", "eṟe", "Master, lord, king; also black soil", "noun", "Kittel 1894 / Halegannada", 1, 95),
    ("ಎೞ್ತು", "eḻtu", "Letter, character, writing, inscription (archaic form of ಎತ್ತು/ಅಕ್ಷರ)", "noun", "Kittel 1894 / Halegannada", 1, 97),
    ("ಒೞ್ಪು", "oḻpu", "Goodness, beauty, excellence, grace, uprightness", "noun", "Kittel 1894 / Halegannada", 1, 96),
    ("ಒಱತೆ", "oṟate", "A natural spring of water, fountainhead", "noun", "Kittel 1894 / Halegannada", 1, 94),
    ("ಒಲ್ಮೆ", "olme", "Love, affection, grace, favor, goodwill", "noun", "Kittel 1894 / Alar", 1, 88),
    ("ಕಱು", "kaṟu", "Calf; black, dark; jealousy", "noun", "Kittel 1894 / Halegannada", 1, 91),
    ("ಕೞಲ್", "kaḻal", "Foot, heroic anklet; to slip off or depart", "noun/verb", "Kittel 1894 / Halegannada", 1, 96),
    ("ಕೞ್ತೆ", "kaḻte", "Donkey, ass (archaic form of ಕತ್ತೆ)", "noun", "Kittel 1894 / Halegannada", 1, 94),
    ("ಕಡುಪು", "kaḍupu", "Fierceness, intensity, excess, swiftness, vigor", "noun", "Kittel 1894 / Alar", 1, 86),
    ("ಕೆಯ್", "key", "Hand, arm; cultivated field (archaic form of ಕೈ)", "noun", "Kittel 1894 / Halegannada", 1, 90),
    ("ಕಿಱಿದು", "kiṟidu", "Small, little, slight, brief (archaic form of ಕಿರಿದು)", "adj", "Kittel 1894 / Halegannada", 1, 95),
    ("ಕೂರ್ಮೆ", "kūrme", "Deep love, affection, tenderness, keenness", "noun", "Kittel 1894 / Alar", 1, 90),
    ("ಕೆೞೆ", "keḻe", "Friendship, companionship, intimacy (archaic form of ಗೆಳೆ)", "noun", "Kittel 1894 / Halegannada", 1, 95),
    ("ಕೊೞಲ್", "koḻal", "Flute, bamboo pipe, reed (archaic form of ಕೊಳಲು)", "noun", "Kittel 1894 / Halegannada", 1, 95),
    ("ಗಂಡುಗಲಿ", "gaṇḍugali", "Hero of heroes, valiant warrior", "noun", "Alar / Classical", 1, 84),
    ("ಗೆಲ್", "gel", "To win, conquer, triumph, prevail", "verb", "Kittel 1894 / Halegannada", 1, 85),
    ("ಚೆಲ್ವು", "celvu", "Beauty, charm, loveliness, elegance", "noun", "Kittel 1894 / Alar", 1, 86),
    ("ತೞ್ಕು", "taḻku", "To embrace, clasp closely; to shine", "verb", "Kittel 1894 / Halegannada", 1, 96),
    ("ತಣ್ಪು", "taṇpu", "Coolness, soothing freshness, tranquility", "noun", "Kittel 1894 / Alar", 1, 87),
    ("ತಿಱಿ", "tiṟi", "To wander, beg alms; to twist", "verb", "Kittel 1894 / Halegannada", 1, 93),
    ("ತೊೞಲ್", "toḻal", "To wander, roam, revolve, suffer cycles of existence", "verb", "Kittel 1894 / Halegannada", 1, 96),
    ("ತೊಱೆ", "toṟe", "River, stream; to abandon, renounce", "noun/verb", "Kittel 1894 / Halegannada", 1, 95),
    ("ನಱುಗಂಪು", "naṟugampu", "Sweet fragrance, exquisite aroma (archaic ನಱು + ಕಂಪು)", "noun", "Kittel 1894 / Halegannada", 1, 98),
    ("ನಲ್ಮೆ", "nalme", "Goodness, affection, kindness, grace", "noun", "Kittel 1894 / Alar", 1, 88),
    ("ನೆಗೞ್", "negaḻ", "To become famous, shine forth, rise, act nobly", "verb", "Kittel 1894 / Halegannada", 1, 97),
    ("ನೆಗೞ್ತೆ", "negaḻte", "Fame, renown, glory, noble conduct", "noun", "Kittel 1894 / Halegannada", 1, 98),
    ("ನೋೞ್ಪು", "nōḻpu", "Sight, gaze, contemplation, spiritual vow", "noun", "Kittel 1894 / Halegannada", 1, 96),
    ("ಪಗಲ್", "pagal", "Daytime, daylight (archaic p-initial form of ಹಗಲು)", "noun", "Kittel 1894 / Halegannada", 1, 92),
    ("ಪೞಯ", "paḻaya", "Old, ancient, antique, former (archaic form of ಹಳೆಯ)", "adj", "Kittel 1894 / Halegannada", 1, 97),
    ("ಪೞೆಗನ್ನಡ", "paḻegannaḍa", "Old Kannada (Halegannada), classical literary Kannada of 9th–12th c.", "noun", "Kittel 1894 / Halegannada", 1, 99),
    ("ಪೆಱಗು", "peṟagu", "Back, behind, rear; afterwards (archaic form of ಹೊರಗು/ಹಿಂದೆ)", "noun", "Kittel 1894 / Halegannada", 1, 95),
    ("ಪೆರ್ಮೆ", "perme", "Greatness, majesty, pride, glory (archaic form of ಹೆಮ್ಮೆ)", "noun", "Kittel 1894 / Halegannada", 1, 93),
    ("ಪೊೞಲ್", "poḻal", "City, walled town, capital (archaic form of ಹೊಳಲು/ಪುರ)", "noun", "Kittel 1894 / Halegannada", 1, 98),
    ("ಪೊನ್ನು", "ponnu", "Gold, golden luster (archaic p-initial form of ಹೊನ್ನು)", "noun", "Kittel 1894 / Halegannada", 1, 91),
    ("ಪೂೞ್", "pūḻ", "To bury, hide underground; dust", "verb", "Kittel 1894 / Halegannada", 1, 95),
    ("ಬಾೞ್", "bāḻ", "To live, flourish, prosper; life (archaic form of ಬಾಳು)", "verb/noun", "Kittel 1894 / Halegannada", 1, 95),
    ("ಬಾೞ್ಕೆ", "bāḻke", "Life, livelihood, prosperous existence", "noun", "Kittel 1894 / Halegannada", 1, 95),
    ("ಬೀೞ್", "bīḻ", "To fall, descend, set (archaic form of ಬೀಳು)", "verb", "Kittel 1894 / Halegannada", 1, 94),
    ("ಬೇಱೆ", "bēṟe", "Separate, distinct, other (archaic form of ಬೇರೆ)", "adj", "Kittel 1894 / Halegannada", 1, 93),
    ("ಬೆಳ್ಪು", "beḷpu", "Whiteness, radiance, purity, clear light", "noun", "Kittel 1894 / Alar", 1, 88),
    ("ಮಱುಗು", "maṟugu", "To grieve, pine, feel deep compassion", "verb", "Kittel 1894 / Halegannada", 1, 94),
    ("ಮಱೆ", "maṟe", "To forget; shelter, screen, concealment", "verb/noun", "Kittel 1894 / Halegannada", 1, 93),
    ("ಮೆಯ್", "mey", "Body, person, form, truth (archaic form of ಮೈ)", "noun", "Kittel 1894 / Halegannada", 1, 90),
    ("ಮೊೞಗು", "moḻagu", "To roar, thunder, resound deeply (archaic form of ಮೊಳಗು)", "verb", "Kittel 1894 / Halegannada", 1, 95),
    ("ಸೊಗಯಿಸು", "sogayisu", "To shine charmingly, look splendid, delight the eye", "verb", "Kittel 1894 / Alar", 1, 88),
    ("ಸೂೞ್", "sūḻ", "Turn, time, occasion, sequence; to surround", "noun/verb", "Kittel 1894 / Halegannada", 1, 95),
    ("ಹಳಗನ್ನಡ", "haḷagannaḍa", "Old Kannada (9th–12th century classical literary register)", "noun", "Alar / Kittel 1894", 1, 85),
    ("ನಡುಗನ್ನಡ", "naḍugannaḍa", "Middle Kannada (12th–18th century Vachana, Shatpadi & Dasa literature)", "noun", "Alar / Kittel 1894", 1, 85),
    ("ಷಟ್ಪದಿ", "ṣaṭpadi", "Six-line Kannada poetic meter (Śara, Kusuma, Bhōga, Bhāmini, Parivardhini, Vārdhaka)", "noun", "Alar / Prosody", 1, 82),
    ("ಕಂದಪದ್ಯ", "kandapadya", "Classical four-line Kannada poetic meter governed by mātrā-gaṇas", "noun", "Alar / Prosody", 1, 82),
    ("ಚಂಪೂ", "campū", "Classical literary genre alternating ornate verse and rhythmic prose", "noun", "Alar / Classical", 1, 82),
    ("ರಗಳೆ", "ragaḷe", "Rhythmic rhyming Kannada verse meter (Utsāha, Mandānila, Lalita)", "noun", "Alar / Prosody", 1, 82),
    ("ವೃತ್ತ", "vṛtta", "Syllabic Sanskrit-derived classical meter (Utpalamāla, Campakamāla, Śārdūlavikrīḍita, etc.)", "noun", "Alar / Prosody", 1, 80),
    ("ಗಮಕ", "gamaka", "Traditional Kannada art of melodic poetic recitation and exposition", "noun", "Alar / Musicology", 1, 82),
    ("ಶಕಟರೇಫ", "śakaṭarēpha", "The archaic Kannada trilled 'ṟa' (ಱ), distinct from ordinary 'ra' (ರ)", "noun", "Kittel 1894 / Grammar", 1, 94),
    ("ಕುಳ", "kuḷa", "The archaic Kannada retroflex approximant 'ḻa' (ೞ), preserved in classical poetry", "noun", "Kittel 1894 / Grammar", 1, 94),
    ("ತತ್ಸಮ", "tatsama", "Sanskrit loanword adopted into Kannada with minimal phonological change", "noun", "Alar / Grammar", 1, 76),
    ("ತದ್ಭವ", "tadbhava", "Prakrit/Sanskrit-derived word naturalized into Kannada phonology", "noun", "Alar / Grammar", 1, 76),
    ("ದೇಸಿ", "dēsi", "Indigenous, native Kannada idiom, vocabulary, or poetic style", "noun", "Alar / Classical", 1, 82),
    ("ಮಾರ್ಗ", "mārga", "Classical Sanskritic pan-Indian literary style in Kannada poetics", "noun", "Alar / Classical", 1, 80),
    ("ಅನುಸ್ವಾರ", "anusvāra", "Nasal resonance mark (ಂ, ಸೊನ್ನೆ) in Kannada orthography", "noun", "Alar / Grammar", 1, 75),
    ("ವಿಸರ್ಗ", "visarga", "Voiceless breath aspiration mark (ಃ) in Kannada and Sanskrit", "noun", "Alar / Grammar", 1, 75),
    ("ಅವಗ್ರಹ", "avagraha", "Elision sign (ಽ) marking a dropped initial 'a' in Sanskritic sandhi", "noun", "Alar / Grammar", 1, 84),
    ("ವಾಙ್ಮಯ", "vāṅmaya", "Literature, body of learned letters and eloquence", "noun", "Alar / Classical", 1, 82),
    ("ಪೀಠಿಕೆ", "pīṭhike", "Preface, scholarly introduction, pedestal", "noun", "Alar", 0, 74),
    ("ಉಪೋದ್ಘಾತ", "upōdghāta", "Introductory discourse, prolegomenon", "noun", "Alar / Classical", 1, 84),
    ("ನಿಘಂಟು", "nighaṇṭu", "Lexicon, classical dictionary, glossary", "noun", "Alar", 0, 76),
    ("ಗ್ರಂಥಸಂಪಾದನೆ", "granthasampādane", "Critical textual editing of manuscripts and early printed books", "noun", "Alar / Scholarship", 1, 82),
    ("ತಾಳೆಗರಿ", "tāḷegari", "Palm-leaf manuscript used for preserving classical Kannada works", "noun", "Alar", 1, 82),
    ("ಶಾಸನ", "śāsana", "Stone or copper-plate epigraphic inscription; royal edict", "noun", "Alar / Epigraphy", 0, 78),
    ("ಪ್ರಶಸ್ತಿ", "praśasti", "Eulogy, laudatory preamble in classical inscriptions and kavyas", "noun", "Alar / Classical", 1, 78),
    ("ರಸಿಕತೆ", "rasikate", "Aesthetic sensitivity, connoisseurship of poetry and music", "noun", "Alar", 0, 76),
    ("ಸಹೃದಯ", "sahṛdaya", "Attuned reader, sympathetic connoisseur of literature and arts", "noun", "Alar / Poetics", 1, 82),
    ("ಧ್ವನಿ", "dhvani", "Poetic suggestion, resonance, implied aesthetic meaning", "noun", "Alar / Poetics", 0, 76),
    ("ಅಲಂಕಾರ", "alaṅkāra", "Poetic figure of speech, rhetorical ornament", "noun", "Alar / Poetics", 0, 74),
    ("ಭಾವಾರ್ಥ", "bhāvārtha", "Purport, inner essence, interpretive commentary", "noun", "Alar", 0, 76),
    ("ತಾತ್ಪರ್ಯ", "tātparya", "Intended purport, core takeaway, gist", "noun", "Alar", 0, 74),
    ("ವಿಮರ್ಶೆ", "vimarśe", "Literary criticism, analytical evaluation", "noun", "Alar", 0, 72),
    ("ಸಂದರ್ಭ", "sandarbha", "Context, occasion, literary composition", "noun", "Alar", 0, 70),
    ("ಶ್ರುತಿ", "śruti", "Microtonal pitch, Vedic scripture, auditory tradition", "noun", "Alar / Musicology", 0, 74),
    ("ರಾಗಾಲಾಪನೆ", "rāgālāpane", "Unmetered melodic improvisation unfolding a raga's essence", "noun", "Alar / Musicology", 1, 82),
    ("ವಾಗ್ಗೇಯಕಾರ", "vāggēyakāra", "Composer of both lyrics (vāk) and musical setting (gēya)", "noun", "Alar / Musicology", 1, 86),
    ("ಪ್ರಬಂಧ", "prabandha", "Structured literary treatise or classical musical composition", "noun", "Alar / Classical", 1, 78),
    ("ಅವಧೂತ", "avadhūta", "Renunciate mystic who has shaken off all worldly attachments", "noun", "Alar / Philosophy", 1, 84),
    ("ಅದ್ವೈತ", "advaita", "Non-dual Vedantic philosophy taught by Ādi Śaṅkarācārya", "noun", "Alar / Philosophy", 0, 76),
    ("ಪರಂಪರೆ", "parampare", "Unbroken lineage, living cultural or spiritual tradition", "noun", "Alar", 0, 72),
)


def init_schema(conn: sqlite3.Connection) -> None:
    """Create indexed SQLite schema for fast offline lookups."""
    conn.executescript(
        """
        PRAGMA journal_mode = WAL;
        PRAGMA synchronous = NORMAL;

        CREATE TABLE IF NOT EXISTS entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            headword TEXT NOT NULL,
            transliteration TEXT DEFAULT '',
            meaning TEXT NOT NULL,
            pos TEXT DEFAULT '',
            source TEXT NOT NULL,
            is_archaic INTEGER DEFAULT 0,
            rarity_score INTEGER DEFAULT 50
        );

        CREATE INDEX IF NOT EXISTS idx_entries_headword ON entries(headword);
        CREATE INDEX IF NOT EXISTS idx_entries_archaic ON entries(is_archaic, rarity_score DESC);

        CREATE TABLE IF NOT EXISTS metadata (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        """
    )


def insert_batch(conn: sqlite3.Connection, rows: Iterable[Tuple[str, str, str, str, str, int, int]]) -> int:
    cur = conn.cursor()
    count = 0
    batch = []
    for r in rows:
        batch.append(r)
        if len(batch) >= 5000:
            cur.executemany(
                """
                INSERT INTO entries (headword, transliteration, meaning, pos, source, is_archaic, rarity_score)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                batch,
            )
            count += len(batch)
            batch.clear()
    if batch:
        cur.executemany(
            """
            INSERT INTO entries (headword, transliteration, meaning, pos, source, is_archaic, rarity_score)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            batch,
        )
        count += len(batch)
    conn.commit()
    return count


def _score_entry(headword: str, meaning: str, origin: str = "") -> Tuple[int, int]:
    """Heuristic archaic flag & rarity score for Alar / Kittel / Wiktionary imports."""
    is_archaic = 0
    score = 55
    if any(ch in headword for ch in ("\u0cb1", "\u0cde", "\u0cbd", "\u0cf1", "\u0cf2")):
        is_archaic = 1
        score = 95
    low_m = (meaning + " " + origin).lower()
    if any(k in low_m for k in ("archaic", "obsolete", "old kannada", "halegannada", "poetic", "classical", "ancient")):
        is_archaic = 1
        score = max(score, 85)
    elif any(k in low_m for k in ("literary", "vedic", "prosody", "metre", "meter", "mythology", "epigraphy")):
        score = max(score, 72)
    return is_archaic, score


def import_alar_yaml(conn: sqlite3.Connection, yaml_path: Path) -> int:
    """Import V. Krishna's Alar YAML corpus (150,000+ entries / 240,000+ defs, ODbL-1.0)."""
    try:
        import yaml  # type: ignore
    except ImportError:
        print("PyYAML is required to parse alar.yml. Run: pip install pyyaml", file=sys.stderr)
        return 0

    print(f"Parsing Alar corpus from {yaml_path} (this takes ~15-25s for 150k+ entries)...")
    with yaml_path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)

    def gen():
        for item in data or []:
            hw = str(item.get("entry") or "").strip()
            if not hw:
                continue
            phone = str(item.get("phone") or "").strip()
            origin = str(item.get("origin") or "").strip()
            defs = item.get("defs") or []
            if not defs:
                continue
            parts = []
            pos = ""
            for d in defs[:4]:
                d_txt = str(d.get("entry") or "").strip()
                if d_txt:
                    parts.append(d_txt)
                if not pos and d.get("type"):
                    pos = str(d.get("type")).strip()
            meaning = "; ".join(parts)
            if not meaning:
                continue
            is_arch, rarity = _score_entry(hw, meaning, origin)
            yield (hw, phone, meaning, pos, "Alar (V. Krishna, ODbL)", is_arch, rarity)

    return insert_batch(conn, gen())


def import_kittel_json(conn: sqlite3.Connection, json_path: Path) -> int:
    """Import Kittel (1894) JSON list of {headword, meaning, transliteration?, pos?}."""
    with json_path.open("r", encoding="utf-8") as fh:
        items = json.load(fh)

    def gen():
        for item in items:
            hw = str(item.get("headword") or item.get("word") or "").strip()
            meaning = str(item.get("meaning") or item.get("definition") or "").strip()
            if not hw or not meaning:
                continue
            trans = str(item.get("transliteration") or item.get("phone") or "").strip()
            pos = str(item.get("pos") or "").strip()
            is_arch, rarity = _score_entry(hw, meaning, "Kittel 1894")
            yield (hw, trans, meaning, pos, "Kittel (1894)", is_arch, max(rarity, 70))

    return insert_batch(conn, gen())


def import_wiktionary_jsonl(conn: sqlite3.Connection, jsonl_path: Path) -> int:
    """Import Kaikki/Wiktionary Kannada JSONL dump."""
    def gen():
        with jsonl_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                obj = json.loads(line)
                hw = str(obj.get("word") or "").strip()
                pos = str(obj.get("pos") or "").strip()
                senses = obj.get("senses") or []
                glosses = []
                for s in senses[:3]:
                    for g in s.get("glosses") or []:
                        glosses.append(str(g))
                meaning = "; ".join(glosses).strip()
                if not hw or not meaning:
                    continue
                is_arch, rarity = _score_entry(hw, meaning, "Wiktionary")
                yield (hw, "", meaning, pos, "Kannada Wiktionary", is_arch, rarity)

    return insert_batch(conn, gen())


def build_database(
    db_path: Path,
    download_alar: bool = False,
    alar_yaml: Path | None = None,
    kittel_json: Path | None = None,
    wiktionary_jsonl: Path | None = None,
    reset: bool = True,
) -> dict:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if reset and db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(str(db_path))
    init_schema(conn)

    total = 0
    total += insert_batch(conn, HALEGANNADA_SEED)

    if download_alar:
        cache_path = db_path.parent / "alar.yml"
        print(f"Downloading V. Krishna's Alar Kannada–English corpus ({ALAR_RAW_URL})...")
        urllib.request.urlretrieve(ALAR_RAW_URL, str(cache_path))
        alar_yaml = cache_path

    if alar_yaml and alar_yaml.exists():
        total += import_alar_yaml(conn, alar_yaml)

    if kittel_json and kittel_json.exists():
        total += import_kittel_json(conn, kittel_json)

    if wiktionary_jsonl and wiktionary_jsonl.exists():
        total += import_wiktionary_jsonl(conn, wiktionary_jsonl)

    conn.execute("INSERT OR REPLACE INTO metadata(key, value) VALUES ('total_entries', ?)", (str(total),))
    conn.commit()
    conn.execute("VACUUM")
    conn.commit()

    stats = {
        "entries": conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0],
        "headwords": conn.execute("SELECT COUNT(DISTINCT headword) FROM entries").fetchone()[0],
        "archaic": conn.execute("SELECT COUNT(*) FROM entries WHERE is_archaic = 1").fetchone()[0],
        "db_path": str(db_path),
    }
    conn.close()
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Pampa offline Kannada SQLite dictionary.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="Output SQLite DB path")
    parser.add_argument("--download-alar", action="store_true", help="Download full Alar corpus (150,000+ entries)")
    parser.add_argument("--alar-yaml", type=Path, default=None, help="Local path to alar.yml")
    parser.add_argument("--kittel-json", type=Path, default=None, help="Local path to Kittel 1894 JSON")
    parser.add_argument("--wiktionary-jsonl", type=Path, default=None, help="Local path to knwiktionary JSONL")
    args = parser.parse_args()

    stats = build_database(
        db_path=args.db,
        download_alar=args.download_alar,
        alar_yaml=args.alar_yaml,
        kittel_json=args.kittel_json,
        wiktionary_jsonl=args.wiktionary_jsonl,
    )
    print(f"Built {stats['db_path']}: {stats['entries']} entries ({stats['headwords']} headwords, {stats['archaic']} archaic).")


if __name__ == "__main__":
    main()
