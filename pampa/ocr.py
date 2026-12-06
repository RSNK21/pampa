"""Stage 2: Layout-aware IndicOCR (0.8B) on Windows (PyTorch CUDA/CPU, ONNX+GGUF, Tesseract, Demo).

Supports:
  1. `bodhan`   — Official `bodhan-ai/indic-ocr` two-stage pipeline (IndicDocLayout + IndicBlockOCR 0.8B)
                  running locally on Windows CUDA or CPU.
  2. `llama_cpp` — Lightweight Windows CPU/Vulkan path using `adidsh/indic-ocr-int8-onnx` /
                  `Hansda/indic-ocr-GGUF` served locally via `llama-server.exe`.
  3. `tesseract` — Offline fallback using Tesseract OCR (`-l kan+eng`) if installed on Windows.
  4. `demo`      — Instant offline demonstration mode for testing the full live UI & exporters
                  with the built-in 1908 vintage Kannada sample scan.
"""

from __future__ import annotations

import base64
import gc
import json
import re
import shutil
import subprocess
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image


@dataclass
class OCRBlock:
    """A single reading-ordered layout block on a scanned page."""

    order: int
    label: str  # "Title", "Section-title", "Paragraph", "Verse", "Footnote", "Page-number"
    text: str
    bbox: Tuple[int, int, int, int] = (0, 0, 0, 0)
    confidence: float = 1.0


@dataclass
class PageOCRResult:
    """Raw OCR output for a single scanned page."""

    page_number: int
    backend_used: str
    elapsed_sec: float
    raw_text: str
    blocks: List[OCRBlock] = field(default_factory=list)
    archaic_chars_found: List[str] = field(default_factory=list)


# Heuristic detector for Kannada verses (ಪದ್ಯಗಳು — ಷಟ್ಪದಿ, ಕಂದಪದ್ಯ, ವೃತ್ತ, ರಗಳೆ, ವಚನ)
VERSE_MARKER_RE = re.compile(r"(॥|।।|\|\||[೧-೯0-9]+\s*॥|ಕಂದ|ಷಟ್ಪದಿ|ವೃತ್ತ|ರಗಳೆ|ಪದ್ಯ)")
ARCHAIC_CHARS = ("\u0cb1", "\u0cde", "\u0cbd", "\u0cf1", "\u0cf2")  # ಱ, ೞ, ಽ, ೱ, ೲ


def detect_archaic_chars(text: str) -> List[str]:
    return [ch for ch in ARCHAIC_CHARS if ch in text]


def tag_kannada_verses(text: str) -> str:
    """Detect and wrap Kannada verse blocks with [VERSE]...[/VERSE] markers if not already tagged."""
    if "[VERSE]" in text:
        return text

    paragraphs = re.split(r"\n\s*\n", text.strip())
    out_blocks: List[str] = []

    for para in paragraphs:
        lines = [ln.rstrip() for ln in para.splitlines() if ln.strip()]
        if not lines:
            continue

        # A Kannada verse typically has 2–8 short/medium lines, or ends with ॥ / ||
        has_danda = any(VERSE_MARKER_RE.search(ln) for ln in lines)
        avg_len = sum(len(ln) for ln in lines) / len(lines)
        is_verse = (2 <= len(lines) <= 8 and avg_len <= 68 and (has_danda or len(lines) in (2, 4, 6)))

        if is_verse:
            out_blocks.append("[VERSE]\n" + "\n".join(lines) + "\n[/VERSE]")
        else:
            out_blocks.append("\n".join(lines))

    return "\n\n".join(out_blocks)


class IndicOCREngine:
    """Windows-native IndicOCR 0.8B orchestrator with automatic backend selection & RAM cleanup."""

    def __init__(
        self,
        backend: str = "auto",
        model_id: str = "bodhan-ai/indic-ocr",
        llama_server_url: str = "http://127.0.0.1:8081",
    ):
        self.requested_backend = backend
        self.model_id = model_id
        self.llama_server_url = llama_server_url.rstrip("/")
        self._active_backend: Optional[str] = None
        self._bodhan_layout = None
        self._bodhan_recognizer = None

    def resolve_backend(self) -> str:
        """Pick the best available local Windows OCR backend."""
        if self._active_backend:
            return self._active_backend

        if self.requested_backend != "auto":
            self._active_backend = self.requested_backend
            return self._active_backend

        # 1. Official bodhan-ai/indic-ocr, if its snapshot (code + weights) is downloaded locally
        if self._find_indic_ocr_repo():
            self._active_backend = "bodhan"
            return self._active_backend

        # 2. Check local llama-server.exe serving IndicOCR GGUF
        if self._check_http_health(f"{self.llama_server_url}/health"):
            self._active_backend = "llama_cpp"
            return self._active_backend

        # 3. Check Tesseract with Kannada traineddata (`kan`)
        tess = shutil.which("tesseract") or shutil.which("tesseract.exe")
        if tess:
            try:
                proc = subprocess.run([tess, "--list-langs"], capture_output=True, text=True, timeout=5)
                if "kan" in (proc.stdout + proc.stderr):
                    self._active_backend = "tesseract"
                    return self._active_backend
            except Exception:
                pass

        # 4. No real OCR engine found: refuse rather than silently returning sample text for a real book.
        raise RuntimeError(
            "No OCR engine found. Install Tesseract (with kan.traineddata in Pampa\\tessdata), "
            "install IndicOCR into .venv, or start llama-server on port 8081. "
            "Use the 'Try 1908 Sample Scan' button to test the app without OCR."
        )

    @staticmethod
    def _check_http_health(url: str) -> bool:
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                return resp.status == 200
        except Exception:
            return False

    def unload(self) -> None:
        """Release OCR weights from RAM/VRAM before Gemma 4 E2B runs (keeps peak RAM ~3.8 GB)."""
        self._bodhan_layout = None
        self._bodhan_recognizer = None
        gc.collect()
        try:
            import torch  # type: ignore

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass

    def recognize_page(self, image_path: Path, page_number: int) -> PageOCRResult:
        """Run layout-aware Kannada OCR on a cleaned 350 DPI page image."""
        t0 = time.perf_counter()
        backend = self.resolve_backend()

        if backend == "bodhan":
            blocks, text = self._run_bodhan(image_path)
        elif backend == "llama_cpp":
            blocks, text = self._run_llama_cpp_vision(image_path)
        elif backend == "tesseract":
            blocks, text = self._run_tesseract(image_path)
        else:
            blocks, text = self._run_demo(page_number)

        text = tag_kannada_verses(text)
        elapsed = round(time.perf_counter() - t0, 2)
        return PageOCRResult(
            page_number=page_number,
            backend_used=backend,
            elapsed_sec=elapsed,
            raw_text=text,
            blocks=blocks,
            archaic_chars_found=detect_archaic_chars(text),
        )

    @staticmethod
    def _find_indic_ocr_repo() -> Optional[str]:
        """Locate the downloaded bodhan-ai/indic-ocr snapshot (its Python code ships inside the repo)."""
        import os

        env_dir = os.environ.get("PAMPA_INDIC_OCR_DIR", "").strip()
        if env_dir and (Path(env_dir) / "indic_ocr.py").is_file():
            return env_dir
        try:
            from huggingface_hub import snapshot_download  # type: ignore

            repo = snapshot_download("bodhan-ai/indic-ocr", local_files_only=True)
            if (Path(repo) / "indic_ocr.py").is_file():
                return repo
        except Exception:
            pass
        return None

    def _run_bodhan(self, image_path: Path) -> Tuple[List[OCRBlock], str]:
        import sys
        import os

        # Windows has no Triton, so never pull Hub kernels (e.g. 'fla'); transformers then uses its torch path.
        os.environ.setdefault("USE_HUB_KERNELS", "NO")
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

        if self._bodhan_layout is None:
            repo = self._find_indic_ocr_repo()
            if not repo:
                raise RuntimeError("bodhan-ai/indic-ocr is not downloaded.")
            if repo not in sys.path:
                sys.path.insert(0, repo)
            from indic_ocr import IndicOCR  # type: ignore

            self._bodhan_layout = IndicOCR.from_pretrained(repo, table_format="markdown")

        page = self._bodhan_layout.parse(str(image_path))
        get = page.get if isinstance(page, dict) else (lambda k, d=None: getattr(page, k, d))

        blocks: List[OCRBlock] = []
        for idx, b in enumerate(get("blocks", None) or []):
            bg = b.get if isinstance(b, dict) else (lambda k, d=None, _b=b: getattr(_b, k, d))
            bbox_raw = bg("bbox_xyxy", None) or bg("bbox", None) or (0, 0, 0, 0)
            try:
                bbox = tuple(int(v) for v in list(bbox_raw)[:4])
            except Exception:
                bbox = (0, 0, 0, 0)
            blocks.append(
                OCRBlock(
                    order=int(bg("order", idx) or idx),
                    label=str(bg("label", "Paragraph") or "Paragraph"),
                    text=str(bg("text", "") or ""),
                    bbox=bbox,  # type: ignore[arg-type]
                    confidence=float(bg("conf", 1.0) or 1.0),
                )
            )
        markdown = get("markdown", "") or "\n\n".join(b.text for b in blocks if b.text)
        return blocks, markdown

    def _run_llama_cpp_vision(self, image_path: Path) -> Tuple[List[OCRBlock], str]:
        """Call local llama-server.exe OpenAI-compatible vision endpoint for IndicOCR GGUF."""
        with image_path.open("rb") as fh:
            b64 = base64.b64encode(fh.read()).decode("ascii")

        payload = {
            "model": "indic-ocr",
            "temperature": 0.0,
            "max_tokens": 2048,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "Transcribe this vintage Kannada book page verbatim in Unicode Kannada. "
                                "Preserve all archaic characters (ಱ, ೞ, ಽ, ಂ, ಃ), Kannada numerals (೦-೯), "
                                "and verse line breaks (ಪದ್ಯಗಳು). Do not modernize spelling or translate."
                            ),
                        },
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    ],
                }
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
        text = data["choices"][0]["message"]["content"].strip()
        return [OCRBlock(order=0, label="Paragraph", text=text)], text

    def _run_tesseract(self, image_path: Path) -> Tuple[List[OCRBlock], str]:
        tess = shutil.which("tesseract") or shutil.which("tesseract.exe") or "tesseract"
        proc = subprocess.run(
            [tess, str(image_path), "stdout", "-l", __import__("os").environ.get("PAMPA_TESS_LANGS", "kan"), "--psm", "3"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        text = proc.stdout.strip()
        return [OCRBlock(order=0, label="Paragraph", text=text)], text

    def _run_demo(self, page_number: int) -> Tuple[List[OCRBlock], str]:
        """Realistic 1908 Kannada OCR output (with intentional OCR word-splits/noise for Gemma 4 diff demo)."""
        time.sleep(0.35)
        if page_number % 2 == 1:
            text = (
                "ಅಧ್ಯಾಯ ೧ : ಪೞೆಗನ್ನಡ ಕಾವ್ಯ ಪರಂಪರೆ\n\n"
                "ಕನ್ನಡ ವಾಙ್ಮಯ ದ ಇತಿಹಾಸದಲ್ಲಿ ಪಂಪನ ಕಾವ್ಯಗಳು ಅಮರ್ದು ಸದೃಶವಾದ "
                "ಸೊಗಯಿಸು ವ ರಸಿಕತೆ ಯನ್ನು ಹೊಂದಿವೆ . ಪ್ರಾಚೀನ ಪೊೞಲ್ ಗಳಲ್ಲಿ ನೆಗೞ್ತೆ "
                "ಪಡೆದ ಕವಿಗಳು ದೇಸಿ ಮತ್ತು ಮಾರ್ಗ ಗಳನ್ನು ಹದವಾಗಿ ಬೆರೆಸಿ ಚಂಪೂ ಕಾವ್ಯಗಳನ್ನು ರಚಿಸಿದರು.\n\n"
                "[VERSE]\n"
                "ಅಱಿವಿನ ಬೆಳ್ಪು ನಱುಗಂಪು ಬೀಱೆ ,\n"
                "ಪೊೞಲ್ ಒೞ್ಪು ನೆಗೞ್ತೆ ಯಿಂದ ಮೆಱೆಯೆ ;\n"
                "ಕಿಱಿದು ಮಾತಿನೊಳ್ ಪೆರ್ಮೆ ಯಂ ತೋಱಿ ,\n"
                "ಬಾೞ್ಕೆ ಯ ಅೞಲ್ ಕಳೆವ ಕಾವ್ಯಮಿದು ॥ ೧ ॥\n"
                "[/VERSE]\n\n"
                "ಈ ಕಂದಪದ್ಯ ದಲ್ಲಿ ಶಕಟರೇಫ (ಱ) ಮತ್ತು ಕುಳ (ೞ) ಅಕ್ಷರಗಳ ಪ್ರಯೋಗವು "
                "ಸಹೃದಯ ರ ಮನಸ್ಸಿಗೆ ತಣ್ಪು ನೀಡುತ್ತದೆ ."
            )
        else:
            text = (
                "ಅಧ್ಯಾಯ ೨ : ಗ್ರಂಥಸಂಪಾದನೆ ಮತ್ತು ತಾಳೆಗರಿ ಸಂರಕ್ಷಣೆ\n\n"
                "೧೯೦೮ ರ ಮೈಸೂರು ಮುದ್ರಣಾಲಯ ದಲ್ಲಿ ಅಚ್ಚಾದ ಈ ಪೞಯ ಗ್ರಂಥದ "
                "ಉಪೋದ್ಘಾತ ದಲ್ಲಿ ವಿದ್ವಾಂಸರು ಷಟ್ಪದಿ , ರಗಳೆ ಹಾಗೂ ಗಮಕ ಪರಂಪರೆಯ "
                "ಮಹತ್ವವನ್ನು ವಿವರಿಸಿದ್ದಾರೆ . ತೊಱೆ ಯಂತೆ ಹರಿಯುವ ಕಾವ್ಯಧಾರೆಯು "
                "ಕೂರ್ಮೆ ಮತ್ತು ನಲ್ಮೆ ಯಿಂದ ಕೂಡಿರುತ್ತದೆ .\n\n"
                "[VERSE]\n"
                "ಎಱಗಿ ಗುರುಪದ ಕೞಲ್ ಗೆ ಭಕ್ತಿಯೊಳ್ ,\n"
                "ಅಲರ್ ದ ಮನದೊಳ್ ಕೆಯ್ ಮುಗಿದು ನಿಂದು ;\n"
                "ಮೊೞಗು ವ ನಾದದೊಳ್ ಭಾವಾರ್ಥ ವಂ ತಿಳಿದು ,\n"
                "ಒಲ್ಮೆ ಯಿಂದ ಬಾೞ್ ವುದೇ ನಿಜವಾದ ಗೆಲ್ ॥ ೨ ॥\n"
                "[/VERSE]\n\n"
                "ಇಲ್ಲಿರುವ ಅಪರೂಪದ ಹಳಗನ್ನಡ ಪದಗಳ ಅರ್ಥವನ್ನು ಕೊನೆಯ ನಿಘಂಟು ಭಾಗದಲ್ಲಿ ನೀಡಲಾಗಿದೆ ."
            )
        return [OCRBlock(order=0, label="Paragraph", text=text)], text
