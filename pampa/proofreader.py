"""Stage 3: Local Gemma 4 (E2B) Proofreader for Windows + Full Diff Audit Log.

Backends:
  1. `ollama`    — Local Ollama server (`http://127.0.0.1:11434`) running `hf.co/ggml-org/gemma-4-E2B-it-GGUF:Q4_0`
  2. `llama_cpp` — Local `llama-server.exe` (`http://127.0.0.1:8081`) or in-process `llama_cpp.Llama`
  3. `rules`     — Deterministic offline Kannada OCR-noise & word-split fixer (zero RAM, always available)
"""

from __future__ import annotations

import difflib
import json
import re
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class DiffChange:
    """A single audited edit made by Gemma 4 (or deterministic rules) on a page."""

    index: int
    kind: str  # "replace" | "delete" | "insert"
    before: str
    after: str
    reason: str = "OCR noise / word-split cleanup"


@dataclass
class ProofreadResult:
    """Proofread page text along with its complete word-level diff audit log."""

    page_number: int
    backend_used: str
    elapsed_sec: float
    original_text: str
    cleaned_text: str
    changes: List[DiffChange] = field(default_factory=list)
    diff_html: str = ""


GEMMA_SYSTEM_PROMPT = """You are a meticulous classical Kannada (ಹಳಗನ್ನಡ / ನಡುಗನ್ನಡ / ಹೊಸಗನ್ನಡ) proofreader for 1900s scanned books.

STRICT RULES:
1. Fix ONLY OCR word-splits (e.g., stray spaces before case suffixes like 'ವಾಙ್ಮಯ ದ' -> 'ವಾಙ್ಮಯದ', 'ರಸಿಕತೆ ಯನ್ನು' -> 'ರಸಿಕತೆಯನ್ನು', 'ಸೊಗಯಿಸು ವ' -> 'ಸೊಗಯಿಸುವ', 'ನೆಗೞ್ತೆ ಯಿಂದ' -> 'ನೆಗೞ್ತೆಯಿಂದ'), stray print noise, and spaces before punctuation ('.', ',', ';', '॥').
2. NEVER modernize archaic Halegannada or Nadugannada spelling! You MUST strictly preserve ಱ (śakaṭarēpha), ೞ (kuḷa), ಽ (avagraha), archaic p-initial words (ಪೊೞಲ್, ಪೞಯ, ಪೆರ್ಮೆ, ಪಗಲ್), and classical sandhi.
3. Preserve all [VERSE] and [/VERSE] tags, line breaks inside verses, and Kannada numerals (೦-೯) exactly.
4. Do NOT translate, summarize, paraphrase, or add commentary. Output ONLY the corrected Kannada text."""


# Deterministic Kannada OCR word-split & punctuation rules (used as pre-pass and offline fallback)
KANNADA_SUFFIX_REJOIN = re.compile(
    r"([\u0C80-\u0CFF]+)\s+"
    r"(ದ|ಯ|ನ|ರ|ವ|ಗೆ|ಕ್ಕೆ|ಯನ್ನು|ವನ್ನು|ಅನ್ನು|ಯಿಂದ|ದಿಂದ|ಇಂದ|ಯಲ್ಲಿ|ದಲ್ಲಿ|ಅಲ್ಲಿ|ಗಳು|ಗಳ|ಗಳಲ್ಲಿ|ಗಳಿಂದ|ಗಳನ್ನು|ಗಳಿಗೆ|ಯಂ|ವಂ|ಒಳ್|ಯೊಳ್|ದೊಳ್)(?=[\s,.;:!?\u0964\u0965]|$)"
)
SPACE_BEFORE_PUNCT = re.compile(r"\s+([,.;:!?])")
MULTI_SPACE = re.compile(r"[ \t]{2,}")
STRAY_NOISE = re.compile(r"[~^`|•■□▪▫]+")


def apply_deterministic_kannada_fixes(text: str) -> str:
    """Fix common Kannada OCR word-splits and vintage scan speckles while preserving ಱ/ೞ and verses."""
    lines = text.splitlines()
    fixed_lines: List[str] = []
    for ln in lines:
        if ln.strip() in ("[VERSE]", "[/VERSE]"):
            fixed_lines.append(ln.strip())
            continue
        s = STRAY_NOISE.sub("", ln)
        # Rejoin broken Kannada case suffixes / participial endings (run twice for chained splits)
        s = KANNADA_SUFFIX_REJOIN.sub(r"\1\2", s)
        s = KANNADA_SUFFIX_REJOIN.sub(r"\1\2", s)
        s = SPACE_BEFORE_PUNCT.sub(r"\1", s)
        s = MULTI_SPACE.sub(" ", s).strip()
        fixed_lines.append(s)
    return "\n".join(fixed_lines)


def compute_word_diff(original: str, cleaned: str) -> Tuple[List[DiffChange], str]:
    """Build a structured word-level diff audit log and safe inline HTML diff."""
    orig_tokens = re.findall(r"\S+|\s+", original)
    clean_tokens = re.findall(r"\S+|\s+", cleaned)

    matcher = difflib.SequenceMatcher(a=orig_tokens, b=clean_tokens)
    changes: List[DiffChange] = []
    html_parts: List[str] = []

    def esc(s: str) -> str:
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    idx = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        a_seg = "".join(orig_tokens[i1:i2])
        b_seg = "".join(clean_tokens[j1:j2])
        if tag == "equal":
            html_parts.append(esc(a_seg))
        elif tag == "replace":
            idx += 1
            changes.append(
                DiffChange(
                    index=idx,
                    kind="replace",
                    before=a_seg.strip(),
                    after=b_seg.strip(),
                    reason="Word-split / OCR character correction",
                )
            )
            html_parts.append(
                f'<del class="diff-del">{esc(a_seg)}</del><ins class="diff-ins">{esc(b_seg)}</ins>'
            )
        elif tag == "delete":
            idx += 1
            changes.append(
                DiffChange(
                    index=idx,
                    kind="delete",
                    before=a_seg.strip(),
                    after="",
                    reason="Removed stray print noise",
                )
            )
            html_parts.append(f'<del class="diff-del">{esc(a_seg)}</del>')
        elif tag == "insert":
            idx += 1
            changes.append(
                DiffChange(
                    index=idx,
                    kind="insert",
                    before="",
                    after=b_seg.strip(),
                    reason="Restored missing character/spacing",
                )
            )
            html_parts.append(f'<ins class="diff-ins">{esc(b_seg)}</ins>')

    return changes, "".join(html_parts)


class GemmaProofreader:
    """Windows-native Gemma 4 (E2B) local proofreader with full diff audit log."""

    def __init__(
        self,
        backend: str = "auto",
        model: str = "hf.co/ggml-org/gemma-4-E2B-it-GGUF:Q4_0",
        ollama_url: str = "http://127.0.0.1:11434",
        llama_server_url: str = "http://127.0.0.1:8081",
        gguf_path: str = "",
    ):
        self.requested_backend = backend
        self.model = model
        self.ollama_url = ollama_url.rstrip("/")
        self.llama_server_url = llama_server_url.rstrip("/")
        self.gguf_path = gguf_path
        self._active_backend: Optional[str] = None

    @staticmethod
    def _http_ok(url: str) -> bool:
        try:
            with urllib.request.urlopen(url, timeout=1.2) as resp:
                return resp.status == 200
        except Exception:
            return False

    def resolve_backend(self) -> str:
        if self._active_backend:
            return self._active_backend

        if self.requested_backend != "auto":
            self._active_backend = self.requested_backend
            return self._active_backend

        if self._http_ok(f"{self.ollama_url}/api/tags"):
            self._active_backend = "ollama"
            return self._active_backend

        if self._http_ok(f"{self.llama_server_url}/health"):
            self._active_backend = "llama_cpp"
            return self._active_backend

        self._active_backend = "rules"
        return self._active_backend

    def proofread_page(self, raw_text: str, page_number: int) -> ProofreadResult:
        t0 = time.perf_counter()
        backend = self.resolve_backend()

        if backend == "off":
            changes, diff_html = compute_word_diff(raw_text, raw_text)
            return ProofreadResult(
                page_number=page_number,
                backend_used="off",
                elapsed_sec=0.0,
                original_text=raw_text,
                cleaned_text=raw_text,
                changes=changes,
                diff_html=diff_html,
            )

        cleaned = raw_text
        used = backend

        # Nothing to proofread: never let an LLM invent text for an empty page.
        if not raw_text.strip():
            changes, diff_html = compute_word_diff(raw_text, raw_text)
            return ProofreadResult(
                page_number=page_number,
                backend_used=f"{backend} (skipped: empty page)",
                elapsed_sec=0.0,
                original_text=raw_text,
                cleaned_text=raw_text,
                changes=changes,
                diff_html=diff_html,
            )

        if backend == "ollama":
            try:
                cleaned = self._run_ollama(raw_text)
            except Exception:
                used = "rules (ollama fallback)"
                cleaned = apply_deterministic_kannada_fixes(raw_text)
        elif backend == "llama_cpp":
            try:
                cleaned = self._run_llama_server(raw_text)
            except Exception:
                used = "rules (llama.cpp fallback)"
                cleaned = apply_deterministic_kannada_fixes(raw_text)
        else:
            cleaned = apply_deterministic_kannada_fixes(raw_text)

        # Safety guard: reject LLM output that is not a light correction of the page
        if used in ("ollama", "llama_cpp"):
            kan = lambda t: sum(1 for ch in t if "\u0c80" <= ch <= "\u0cff")
            k_in, k_out = kan(raw_text), kan(cleaned)
            if k_in and (k_out < 0.8 * k_in or k_out > 1.25 * k_in):
                cleaned = apply_deterministic_kannada_fixes(raw_text)
                used += " [rejected: rewrote too much]"

        # Safety guard: ensure archaic ಱ / ೞ were never silently dropped by an LLM
        for arch in ("\u0cb1", "\u0cde"):
            if arch in raw_text and arch not in cleaned:
                cleaned = apply_deterministic_kannada_fixes(raw_text)
                used += " [archaic-guard]"
                break

        changes, diff_html = compute_word_diff(raw_text, cleaned)
        elapsed = round(time.perf_counter() - t0, 2)
        return ProofreadResult(
            page_number=page_number,
            backend_used=used,
            elapsed_sec=elapsed,
            original_text=raw_text,
            cleaned_text=cleaned,
            changes=changes,
            diff_html=diff_html,
        )

    def _run_ollama(self, text: str) -> str:
        payload = {
            "model": self.model,
            "stream": False,
            "options": {"temperature": 0.1, "num_ctx": 4096},
            "messages": [
                {"role": "system", "content": GEMMA_SYSTEM_PROMPT},
                {"role": "user", "content": text},
            ],
        }
        req = urllib.request.Request(
            f"{self.ollama_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["message"]["content"].strip()

    def _run_llama_server(self, text: str) -> str:
        payload = {
            "model": "gemma-4-e2b",
            "temperature": 0.1,
            "max_tokens": 2048,
            "messages": [
                {"role": "system", "content": GEMMA_SYSTEM_PROMPT},
                {"role": "user", "content": text},
            ],
        }
        req = urllib.request.Request(
            f"{self.llama_server_url}/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"].strip()
