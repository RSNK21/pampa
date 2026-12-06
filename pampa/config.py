"""Windows-first configuration for Pampa (ಪಂಪ)."""

from __future__ import annotations

import os
import platform
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
FONTS_DIR = ROOT_DIR / "fonts"
JOBS_DIR = ROOT_DIR / "workspace_jobs"
DEFAULT_DICT_PATH = DATA_DIR / "pampa_dict.sqlite"

# Print trim sizes supported by the LuaLaTeX & DOCX exporters (width_mm, height_mm)
TRIM_SIZES: Dict[str, Tuple[float, float, str]] = {
    "6x9": (152.4, 228.6, "6×9 in Trade Book"),
    "crown_1_8": (127.0, 190.0, "1/8th Crown (127×190 mm, Classic Kannada)"),
    "a5": (148.0, 210.0, "A5 (148×210 mm)"),
}

# Verified local Windows model defaults (zero cloud APIs)
DEFAULT_INDIC_OCR_MODEL = os.environ.get("PAMPA_OCR_MODEL", "bodhan-ai/indic-ocr")
DEFAULT_INDIC_OCR_GGUF_REPO = os.environ.get("PAMPA_OCR_GGUF_REPO", "adidsh/indic-ocr-int8-onnx")
DEFAULT_GEMMA_OLLAMA_MODEL = os.environ.get(
    "PAMPA_GEMMA_OLLAMA_MODEL",
    "hf.co/ggml-org/gemma-4-E2B-it-GGUF:Q4_0",
)
DEFAULT_GEMMA_GGUF_REPO = os.environ.get(
    "PAMPA_GEMMA_GGUF_REPO",
    "ggml-org/gemma-4-E2B-it-GGUF",
)
DEFAULT_GEMMA_GGUF_FILE = os.environ.get(
    "PAMPA_GEMMA_GGUF_FILE",
    "gemma-4-E2B-it-Q4_0.gguf",
)
DEFAULT_OLLAMA_URL = os.environ.get("PAMPA_OLLAMA_URL", "http://127.0.0.1:11434")
DEFAULT_LLAMA_SERVER_URL = os.environ.get("PAMPA_LLAMA_SERVER_URL", "http://127.0.0.1:8081")


@dataclass
class PipelineConfig:
    """Runtime settings for a Pampa book revival job."""

    dpi: int = 350
    deskew: bool = True
    denoise: bool = True
    extract_portraits: bool = True

    # OCR backend: "auto" | "bodhan" | "llama_cpp" | "tesseract" | "demo"
    ocr_backend: str = "auto"
    ocr_model: str = DEFAULT_INDIC_OCR_MODEL

    # Proofreader backend: "auto" | "ollama" | "llama_cpp" | "rules" | "off"
    proofread_backend: str = "auto"
    proofread_model: str = DEFAULT_GEMMA_OLLAMA_MODEL
    ollama_url: str = DEFAULT_OLLAMA_URL
    llama_server_url: str = DEFAULT_LLAMA_SERVER_URL
    gemma_gguf_path: str = ""

    # Dictionary & Rare Word Spotlight
    dict_path: Path = field(default_factory=lambda: DEFAULT_DICT_PATH)
    max_spotlight_per_page: int = 12

    # Book Output Settings
    book_title: str = "ಪುನರುಜ್ಜೀವಿತ ಕನ್ನಡ ಗ್ರಂಥ"
    book_author: str = ""
    trim_size: str = "6x9"  # "6x9" | "crown_1_8" | "a5"
    kannada_font: str = "Noto Serif Kannada"  # or "Tiro Kannada"
    kannada_numerals: bool = True
    include_glossary: bool = True
    page_range: str = ""  # e.g., "1-5" or "" for all pages


def detect_windows_environment() -> Dict[str, object]:
    """Inspect local Windows capabilities (GPU, LuaLaTeX, Ollama, llama.cpp, Tesseract, RAM)."""
    info: Dict[str, object] = {
        "os": platform.system(),
        "os_release": platform.release(),
        "python": platform.python_version(),
        "lualatex": shutil.which("lualatex") or shutil.which("lualatex.exe") or "",
        "ollama": shutil.which("ollama") or shutil.which("ollama.exe") or "",
        "llama_server": (
            shutil.which("llama-server")
            or shutil.which("llama-server.exe")
            or shutil.which("llama")
            or ""
        ),
        "tesseract": shutil.which("tesseract") or shutil.which("tesseract.exe") or "",
        "dict_exists": DEFAULT_DICT_PATH.exists(),
        "cuda_available": False,
        "gpu_name": "CPU (DirectML / AVX2)",
    }

    try:
        import torch  # type: ignore

        if torch.cuda.is_available():
            info["cuda_available"] = True
            info["gpu_name"] = torch.cuda.get_device_name(0)
    except Exception:
        pass

    return info


def get_process_ram_mb() -> float:
    """Return current process resident memory in MB (Windows & POSIX compatible)."""
    try:
        import psutil  # type: ignore

        return round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1)
    except Exception:
        pass

    if platform.system() == "Windows":
        try:
            import ctypes
            from ctypes import wintypes

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            pmc = PROCESS_MEMORY_COUNTERS()
            pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
                return round(pmc.WorkingSetSize / (1024 * 1024), 1)
        except Exception:
            return 0.0
    else:
        try:
            import resource

            rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            # Linux returns KB, macOS returns bytes
            divisor = 1024.0 if platform.system() == "Linux" else (1024.0 * 1024.0)
            return round(rss / divisor, 1)
        except Exception:
            return 0.0
    return 0.0
