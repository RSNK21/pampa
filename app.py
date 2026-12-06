#!/usr/bin/env python3
"""Pampa (ಪಂಪ) — 100% Local Windows Kannada Book Revival App.

Usage:
    # Launch local web UI (opens automatically in your Windows browser)
    python app.py

    # Run headless CLI on a scanned Kannada PDF
    python app.py --cli old_kannada_book.pdf --title "ಕರ್ನಾಟಕ ಕಾವ್ಯಮಂಜರಿ" --trim 6x9
"""

from __future__ import annotations

import argparse
import threading
import time
import webbrowser
from pathlib import Path

from pampa.config import JOBS_DIR, PipelineConfig, detect_windows_environment
from pampa.pipeline import run_book_pipeline


def _open_browser_later(url: str) -> None:
    time.sleep(1.2)
    webbrowser.open(url)


def main() -> None:
    parser = argparse.ArgumentParser(description="Pampa (ಪಂಪ) — 100% Local Kannada Book Revival App for Windows")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    parser.add_argument("--cli", type=Path, default=None, help="Run headless CLI on a PDF file instead of web UI")
    parser.add_argument("--out", type=Path, default=None, help="Output directory for --cli mode")
    parser.add_argument("--title", default="ಪುನರುಜ್ಜೀವಿತ ಕನ್ನಡ ಗ್ರಂಥ", help="Book title")
    parser.add_argument("--author", default="", help="Book author")
    parser.add_argument("--trim", default="6x9", choices=["6x9", "crown_1_8", "a5"], help="Print trim size")
    parser.add_argument("--font", default="Noto Serif Kannada", help="Kannada typeface (Noto Serif Kannada or Tiro Kannada)")
    parser.add_argument("--dpi", type=int, default=350, help="Scan render DPI (default: 350)")
    parser.add_argument("--pages", default="", help="Optional page range, e.g. 1-5")
    parser.add_argument("--ocr", default="auto", choices=["auto", "bodhan", "llama_cpp", "tesseract", "demo"])
    parser.add_argument("--proofread", default="auto", choices=["auto", "ollama", "llama_cpp", "rules", "off"])
    args = parser.parse_args()

    if args.cli:
        pdf_path = args.cli.resolve()
        if not pdf_path.exists():
            raise SystemExit(f"PDF not found: {pdf_path}")
        out_dir = args.out.resolve() if args.out else (JOBS_DIR / f"cli_{pdf_path.stem}")
        cfg = PipelineConfig(
            dpi=args.dpi,
            ocr_backend=args.ocr,
            proofread_backend=args.proofread,
            book_title=args.title,
            book_author=args.author,
            trim_size=args.trim,
            kannada_font=args.font,
            page_range=args.pages,
        )

        def log_evt(evt: dict) -> None:
            t = evt.get("type")
            if t == "stage":
                print(f"[{evt.get('stage')}] {evt.get('message')} (RAM: {evt.get('ram_mb')} MB)")
            elif t == "page_complete":
                print(
                    f"  -> Page {evt.get('page')} done: {evt.get('edit_count')} proofread edits, "
                    f"{len(evt.get('rare_words') or [])} rare words spotted."
                )
            elif t == "job_complete":
                print(f"\nCompleted in {evt.get('elapsed_sec')}s | Peak RAM: {evt.get('peak_ram_mb')} MB")

        res = run_book_pipeline(pdf_path=pdf_path, work_dir=out_dir, config=cfg, job_id="cli", emit=log_evt)
        print("Exports saved to:", res.exports.docx_path.parent)
        return

    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        busy = probe.connect_ex((args.host, args.port)) == 0
    if busy:
        print("=" * 64)
        print(f"  Pampa is ALREADY RUNNING at http://{args.host}:{args.port}")
        print("  Close the other Pampa window first (it may be running older code),")
        print("  then double-click run_pampa.bat again.")
        print("=" * 64)
        return

    env = detect_windows_environment()
    url = f"http://{args.host}:{args.port}"
    print("=" * 64)
    print("  ಪಂಪ (Pampa) — 100% Local Kannada Book Revival App (Windows)")
    print(f"  URL: {url}")
    print(f"  Device: {env['gpu_name']} | LuaLaTeX: {'YES' if env['lualatex'] else 'NOT FOUND'}")
    print("=" * 64)

    if not args.no_browser:
        threading.Thread(target=_open_browser_later, args=(url,), daemon=True).start()

    import uvicorn

    uvicorn.run("pampa.server:app", host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
