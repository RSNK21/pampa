"""Synthesize a realistic 2-page faded, skewed 1908 Kannada book scan PDF for instant offline testing."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def create_sample_vintage_pdf(out_pdf_path: Path) -> Path:
    """Create a 2-page sepia-aged, slightly skewed 1908 scanned Kannada book PDF with a vintage portrait plate."""
    out_pdf_path.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(1908)
    pages = []

    for page_idx in range(1, 3):
        w, h = 1240, 1754  # ~150 DPI base page (upscaled to 350 DPI by scanner)
        # Aged yellowing 1900s paper gradient
        y_grad = np.linspace(236, 220, h, dtype=np.float32)[:, None]
        x_grad = np.linspace(-8, 8, w, dtype=np.float32)[None, :]
        base = np.clip(y_grad + x_grad, 195, 245)
        noise = rng.normal(0, 6.5, size=(h, w))
        r = np.clip(base + noise, 0, 255).astype(np.uint8)
        g = np.clip(base - 8 + noise, 0, 255).astype(np.uint8)
        b = np.clip(base - 26 + noise, 0, 255).astype(np.uint8)
        img = Image.fromarray(np.stack([r, g, b], axis=-1), mode="RGB")
        draw = ImageDraw.Draw(img)

        # Vintage double border header rule
        draw.line([(120, 140), (w - 120, 140)], fill=(65, 55, 45), width=3)
        draw.line([(120, 150), (w - 120, 150)], fill=(95, 85, 70), width=1)

        if page_idx == 1:
            # Vintage framed portrait / woodcut medallion in upper-center
            px0, py0, px1, py1 = 370, 210, 870, 620
            draw.rectangle([px0, py0, px1, py1], fill=(155, 142, 122), outline=(45, 38, 32), width=6)
            draw.rectangle([px0 + 14, py0 + 14, px1 - 14, py1 - 14], outline=(65, 55, 45), width=2)
            # Stylized classical poet silhouette & halftone hatching
            for hy in range(py0 + 24, py1 - 24, 8):
                draw.line([(px0 + 24, hy), (px1 - 24, hy)], fill=(120, 108, 92), width=2)
            draw.ellipse([545, 275, 695, 425], fill=(72, 62, 52), outline=(38, 32, 26), width=4)
            draw.pieslice([465, 425, 775, 600], 180, 360, fill=(62, 54, 46), outline=(38, 32, 26), width=4)
            text_start_y = 690
        else:
            text_start_y = 240

        # Simulated faded printed Kannada text lines (realistic line spacing & ink wear)
        y = text_start_y
        for block in range(3):
            line_count = 4 if block == 1 else 6
            indent = 190 if block == 1 else 135
            right_pad = 220 if block == 1 else 135
            for _ in range(line_count):
                if y > h - 180:
                    break
                x = indent
                while x < w - right_pad:
                    word_w = int(rng.integers(55, 145))
                    if x + word_w > w - right_pad:
                        break
                    # Draw curved letterform strokes to emulate faded letterpress print
                    ink = int(rng.integers(48, 88))
                    draw.rounded_rectangle(
                        [x, y, x + word_w, y + 18],
                        radius=6,
                        fill=(ink, ink - 4, ink - 10),
                    )
                    x += word_w + int(rng.integers(14, 28))
                y += 42
            y += 38

        # Add slight vintage foxing speckles and 1.8° scan skew
        for _ in range(45):
            fx = int(rng.integers(40, w - 40))
            fy = int(rng.integers(40, h - 40))
            fr = int(rng.integers(2, 6))
            draw.ellipse([fx - fr, fy - fr, fx + fr, fy + fr], fill=(165, 145, 115))

        skew = 1.8 if page_idx == 1 else -1.5
        img = img.rotate(skew, resample=Image.BICUBIC, fillcolor=(232, 224, 206))
        img = img.filter(ImageFilter.GaussianBlur(radius=0.5))
        pages.append(img)

    pages[0].save(str(out_pdf_path), "PDF", resolution=150.0, save_all=True, append_images=pages[1:])
    return out_pdf_path
