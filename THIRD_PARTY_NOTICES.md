# Third-party components

## Inspiration

Pampa is inspired by Pothana (పోతన), a local app for reviving old scanned Telugu books, created by Ashok Viswanadha (@ashokiiit) and announced on 2 December 2026: https://x.com/ashokiiit/status/2127995930163249210. Pampa adapts its design (the five-stage pipeline, the rare-word spotlight, the glossary appendix and the output formats) for Kannada and Windows. Please keep this credit in any copy or fork.

Pampa's own code is covered by the licence in `LICENSE`. The components below have their own licences. Most of them are downloaded by the setup scripts rather than stored in this repository.

## Dictionary

Alar Kannada–English dictionary by V. Krishna, https://github.com/alar-dict/data. Open Database License (ODbL) 1.0. Setup downloads it and packs it into `data/pampa_dict.sqlite`. If you share a database built from it, the ODbL's attribution and share-alike terms apply to that database.

The small Halegannada seed list shipped in `data/pampa_dict.sqlite` is part of Pampa.

## OCR

IndicOCR by Bodhan AI and AI4Bharat, https://huggingface.co/bodhan-ai/indic-ocr. Bodhan AI Open Model License and Indic Open Model License v1.0, with some components under Apache 2.0. Not included here; each user downloads it after accepting the licence. Among other conditions, the licence requires credit, passes the same licence on to derivatives, and does not allow offering the model as a hosted service or API to others without written approval from Bodhan AI. Read the licence on the model page before redistributing or hosting anything built on it.

Tesseract OCR, https://github.com/tesseract-ocr/tesseract, and the `tessdata_best` Kannada and English models. Apache License 2.0. Installed by setup.

## Proofreader

Gemma 4 by Google, run through Ollama. Use is subject to the Gemma terms of use published by Google. The model is downloaded by Ollama during setup and is not included here. Ollama itself is MIT licensed.

## Fonts

Noto Serif Kannada and Tiro Kannada, from Google Fonts. SIL Open Font License 1.1. Downloaded by setup into `fonts/`.

## Python libraries

FastAPI, Uvicorn, pypdfium2, OpenCV, Pillow, NumPy, python-docx, psutil, PyYAML, PyTorch, Transformers, Accelerate and Hugging Face Hub, each under its own open-source licence (MIT, BSD, Apache 2.0 or similar). They are installed from PyPI and not stored here.
