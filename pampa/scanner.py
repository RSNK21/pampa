"""Stage 1: 350 DPI PDF rendering, deskewing, vintage scan cleanup, and portrait extraction."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image


@dataclass
class ExtractedPortrait:
    """Metadata for a vintage portrait or woodcut illustration extracted from a scanned page."""

    page_number: int
    index: int
    file_path: Path
    bbox: Tuple[int, int, int, int]  # (x, y, w, h)
    width: int
    height: int
    caption_hint: str = ""


@dataclass
class ScannedPage:
    """Artifacts generated during Stage 1 scan cleanup for a single page."""

    page_number: int
    raw_image_path: Path
    cleaned_image_path: Path
    skew_angle_deg: float
    width: int
    height: int
    dpi: int
    portraits: List[ExtractedPortrait] = field(default_factory=list)


def parse_page_range(page_range: str, total_pages: int) -> List[int]:
    """Parse 1-based page range string like '1-3,5' into sorted 1-based page numbers."""
    if not page_range or not page_range.strip():
        return list(range(1, total_pages + 1))

    pages = set()
    for part in page_range.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_s, end_s = part.split("-", 1)
            start = max(1, int(start_s.strip()))
            end = min(total_pages, int(end_s.strip()))
            for p in range(start, end + 1):
                pages.add(p)
        else:
            p = int(part)
            if 1 <= p <= total_pages:
                pages.add(p)
    return sorted(pages) if pages else list(range(1, total_pages + 1))


def get_pdf_page_count(pdf_path: Path) -> int:
    """Return the number of pages in a PDF using pypdfium2 (no Poppler needed on Windows)."""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf_path))
    count = len(doc)
    doc.close()
    return count


def render_pdf_page(pdf_path: Path, page_number: int, dpi: int = 350) -> np.ndarray:
    """Render a 1-based PDF page at target DPI into an RGB numpy array via pypdfium2."""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        page = doc[page_number - 1]
        scale = dpi / 72.0
        bitmap = page.render(scale=scale, rotation=0)
        pil_img = bitmap.to_pil().convert("RGB")
        return np.array(pil_img)
    finally:
        doc.close()


def estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate small page skew angle in degrees (-12° to +12°) using text-line projection."""
    h, w = gray.shape[:2]
    # Downsample for fast, robust angle search
    scale = min(1.0, 1200.0 / max(h, w))
    small = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

    # Adaptive binary inverse (ink = 255)
    blur = cv2.GaussianBlur(small, (5, 5), 0)
    _, thresh = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # Dilate horizontally to fuse Kannada syllables into text lines
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 3))
    dilated = cv2.dilate(thresh, kernel, iterations=1)

    # Coarse-to-fine projection profile variance maximization
    def score_angle(angle: float) -> float:
        center = (dilated.shape[1] / 2.0, dilated.shape[0] / 2.0)
        M = cv2.getRotationMatrix2D(center, angle, 1.0)
        rot = cv2.warpAffine(dilated, M, (dilated.shape[1], dilated.shape[0]), flags=cv2.INTER_NEAREST)
        proj = np.sum(rot, axis=1, dtype=np.float64)
        return float(np.var(proj))

    best_angle = 0.0
    best_score = score_angle(0.0)

    # Coarse search: -6° to +6° in 0.5° steps
    for a in np.arange(-6.0, 6.25, 0.5):
        s = score_angle(float(a))
        if s > best_score:
            best_score = s
            best_angle = float(a)

    # Fine search around best_angle: ±0.5° in 0.1° steps
    for a in np.arange(best_angle - 0.5, best_angle + 0.55, 0.1):
        s = score_angle(float(a))
        if s > best_score:
            best_score = s
            best_angle = float(a)

    if abs(best_angle) < 0.15:
        return 0.0
    return round(best_angle, 2)


def rotate_image(img: np.ndarray, angle_deg: float) -> np.ndarray:
    """Rotate image by angle_deg with clean paper-white border fill."""
    if abs(angle_deg) < 0.15:
        return img
    h, w = img.shape[:2]
    center = (w / 2.0, h / 2.0)
    M = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
    border_val = (255, 255, 255) if img.ndim == 3 else 255
    return cv2.warpAffine(
        img,
        M,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=border_val,
    )


def clean_vintage_scan(rgb: np.ndarray, denoise: bool = True) -> np.ndarray:
    """Flatten yellowed/faded paper by dividing out a smooth background estimate.

    Keeps anti-aliased Kannada strokes and ottaksharas intact (no 1-bit thresholding).
    """
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape[:2]

    # Background = paper: work at 1/4 scale, remove ink with a max filter, then smooth heavily.
    small = cv2.resize(gray, (max(1, w // 4), max(1, h // 4)), interpolation=cv2.INTER_AREA)
    small = cv2.medianBlur(small, 3)  # drop grain before the max filter so it is not amplified
    k = max(7, (min(small.shape[:2]) // 60) | 1)
    bg_small = cv2.dilate(small, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    bg_small = cv2.medianBlur(bg_small, min(255, (k * 3) | 1))
    bg_small = cv2.GaussianBlur(bg_small, (0, 0), k)
    bg = cv2.resize(bg_small, (w, h), interpolation=cv2.INTER_CUBIC).astype(np.float32)
    bg = np.maximum(bg, 1.0)

    flat = np.clip(gray.astype(np.float32) / bg * 255.0, 0, 255)

    if denoise:
        flat = cv2.GaussianBlur(flat, (3, 3), 0.6)

    # Contrast: paper -> white, darkest ink -> near black. Faded ink gets darkened gently.
    ink_level = float(np.percentile(flat, 0.5))
    white_level = 235.0
    if white_level - ink_level > 20:
        flat = (flat - ink_level) * (255.0 / (white_level - ink_level))
    out = np.clip(flat, 0, 255).astype(np.uint8)
    return cv2.cvtColor(out, cv2.COLOR_GRAY2RGB)


def extract_vintage_portraits(
    rgb: np.ndarray,
    page_number: int,
    portraits_dir: Path,
) -> List[ExtractedPortrait]:
    """Detect and crop vintage portraits, plates, or woodcut illustrations from a page."""
    portraits_dir.mkdir(parents=True, exist_ok=True)
    h, w = rgb.shape[:2]
    page_area = float(h * w)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

    # Adaptive paper-relative threshold so yellowed/sepia 1900s paper stays background
    paper_level = float(np.percentile(gray, 75))
    thresh_val = max(80, min(215, int(paper_level - 32)))
    _, binary = cv2.threshold(gray, thresh_val, 255, cv2.THRESH_BINARY_INV)

    # Close interior halftone dots / shading into solid regions
    k_size = max(15, int(min(h, w) * 0.015) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k_size, k_size))
    closed = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel, iterations=2)

    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    extracted: List[ExtractedPortrait] = []

    candidates = []
    for cnt in contours:
        x, y, cw, ch = cv2.boundingRect(cnt)
        area = float(cw * ch)
        area_ratio = area / page_area

        # Portrait / illustration heuristics:
        # - Between 4% and 65% of the page area
        # - Not a thin rule or single line of text
        # - Aspect ratio between 0.35 and 2.8
        if not (0.04 <= area_ratio <= 0.65):
            continue
        if cw < w * 0.16 or ch < h * 0.12:
            continue
        aspect = cw / max(ch, 1)
        if not (0.35 <= aspect <= 2.8):
            continue

        # Check ink density & grayscale texture variance (portraits/plates have denser ink
        # or halftone/frame borders than normal sparse Kannada prose paragraphs)
        roi_bin = binary[y : y + ch, x : x + cw]
        ink_density = float(np.mean(roi_bin > 0))
        roi_gray = gray[y : y + ch, x : x + cw]
        midtone_ratio = float(np.mean((roi_gray > 45) & (roi_gray < 210)))

        # Check if region has a solid rectangular frame or rich halftone/ink fill
        border_strip = np.concatenate([
            roi_bin[0 : min(12, ch), :].ravel(),
            roi_bin[max(0, ch - 12) : ch, :].ravel(),
        ])
        border_ink = float(np.mean(border_strip > 0))

        is_portrait = (ink_density >= 0.24) or (midtone_ratio >= 0.14) or (border_ink >= 0.35 and ink_density >= 0.12)
        if is_portrait:
            candidates.append((y, x, cw, ch))

    # Sort top-to-bottom
    candidates.sort(key=lambda b: (b[0], b[1]))

    for idx, (y, x, cw, ch) in enumerate(candidates, start=1):
        pad = int(min(h, w) * 0.008)
        x0 = max(0, x - pad)
        y0 = max(0, y - pad)
        x1 = min(w, x + cw + pad)
        y1 = min(h, y + ch + pad)
        crop = rgb[y0:y1, x0:x1]

        out_path = portraits_dir / f"page_{page_number:04d}_portrait_{idx:02d}.png"
        Image.fromarray(crop).save(out_path, format="PNG")
        extracted.append(
            ExtractedPortrait(
                page_number=page_number,
                index=idx,
                file_path=out_path,
                bbox=(x0, y0, x1 - x0, y1 - y0),
                width=x1 - x0,
                height=y1 - y0,
                caption_hint=f"ಚಿತ್ರ {page_number}.{idx} (ಪುಟ {page_number})",
            )
        )

    return extracted


def process_pdf_page(
    pdf_path: Path,
    page_number: int,
    work_dir: Path,
    dpi: int = 350,
    deskew: bool = True,
    denoise: bool = True,
    extract_portraits: bool = True,
) -> ScannedPage:
    """Run full Stage 1 scan cleanup on a single PDF page."""
    raw_dir = work_dir / "raw_pages"
    clean_dir = work_dir / "clean_pages"
    portraits_dir = work_dir / "portraits"
    raw_dir.mkdir(parents=True, exist_ok=True)
    clean_dir.mkdir(parents=True, exist_ok=True)

    rgb = render_pdf_page(pdf_path, page_number, dpi=dpi)
    raw_path = raw_dir / f"page_{page_number:04d}_raw.png"
    Image.fromarray(rgb).save(raw_path, format="PNG")

    angle = 0.0
    working = rgb
    if deskew:
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        angle = estimate_skew_angle(gray)
        if abs(angle) >= 0.15:
            working = rotate_image(rgb, angle)

    portraits: List[ExtractedPortrait] = []
    if extract_portraits:
        portraits = extract_vintage_portraits(working, page_number, portraits_dir)

    cleaned = clean_vintage_scan(working, denoise=denoise)
    clean_path = clean_dir / f"page_{page_number:04d}_clean.png"
    Image.fromarray(cleaned).save(clean_path, format="PNG")

    return ScannedPage(
        page_number=page_number,
        raw_image_path=raw_path,
        cleaned_image_path=clean_path,
        skew_angle_deg=angle,
        width=cleaned.shape[1],
        height=cleaned.shape[0],
        dpi=dpi,
        portraits=portraits,
    )
