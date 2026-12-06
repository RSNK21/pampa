# ಪಂಪ Pampa

Pampa turns scanned Kannada books into editable text on your own Windows computer. Drop in a PDF of an old book, and page by page it cleans the scan, reads the Kannada, proofreads it, and gives you a Word file you can correct and print. Nothing is uploaded anywhere.

It was built for the books that never got a Unicode edition: old printings of kāvya, music treatises, grammars, the kind of volume that survives only as a photocopy in someone's cupboard.

## Inspired by Pothana

Pampa owes its idea and its shape to [Pothana (పోతన)](https://x.com/ashokiiit/status/2127995930163249210), a fully local app for reviving old scanned Telugu books, made and shared by Ashok Viswanadha ([@ashokiiit](https://x.com/ashokiiit)) on 2 December 2026. The pipeline here follows his design: scan cleanup, IndicOCR for the text, a local Gemma 4 proofreader with a change log, an offline dictionary, a live rare-word spotlight, a glossary at the back of the book, and Word and LaTeX outputs.

Pothana was written for Telugu on a Mac. Pampa carries the idea to Kannada and Windows, and adds hand correction, Word export at any point during a run, and a library of past books. The name follows his lead too: Pothana for Telugu, Pampa, the ādikavi, for Kannada.

Thank you, Ashok, for building it and putting it out in the open.

## What it does

- Cleans yellowed, uneven scans and straightens tilted pages.
- Reads the text with IndicOCR (a 0.8B model from Bodhan AI and AI4Bharat that handles old typefaces well) or, as a fallback, Tesseract.
- Proofreads each page with Gemma 4 running locally through Ollama, with guards that stop it from rewriting the page or "modernising" ಱ and ೞ.
- Finds rare and archaic words, shows their meanings from a 156,000-entry Kannada–English dictionary, and builds a glossary at the back of the book.
- Lets you correct any page by hand in the browser. Your corrections go into every download.
- Downloads as Word (.docx), Markdown, plain text, or LaTeX. The Word file is ready from the first finished page, so you can start reading while the rest of the book is still being processed.
- Keeps a library of every book you have run.

## What you need

- Windows 10 or 11 with an internet connection for the first setup. After that it runs offline.
- About 10 GB of free disk space for the full setup.
- 16 GB of RAM or more is comfortable.
- An NVIDIA graphics card is strongly recommended for IndicOCR. It works on an RTX 3050 with 8 GB. Without one, use Tesseract, which runs on any PC.

## Install

1. On this page, click Code, then Download ZIP, and unzip it somewhere with space, for example `D:\Pampa`.
2. Double-click `install_all.bat`. It installs Python if needed, the app's packages, Tesseract, Ollama and the Gemma proofreader, and downloads the dictionary, fonts and Kannada OCR data. Allow it when Windows asks for permission. Expect 20 to 40 minutes, mostly downloads.
3. Double-click `run_pampa.bat`. Your browser opens Pampa at `http://127.0.0.1:8765`.

Try `run_sample.bat` first if you want to check that everything works on a single test page.

### Adding IndicOCR (recommended)

IndicOCR gives much better results on old metal typefaces than Tesseract, but its makers ask each user to accept their licence first.

1. Make a free account at huggingface.co, open the `bodhan-ai/indic-ocr` model page and accept the licence.
2. Create a Read token at huggingface.co/settings/tokens.
3. Double-click `get_indic_ocr.bat` and paste the token when asked. Paste it only into that window, never into a chat or an email.

It downloads the model (about 2 GB) and the GPU version of PyTorch (about 3 GB). Pampa then uses IndicOCR automatically. If your computer is already signed in to a different Hugging Face account, use `get_indic_ocr_new_login.bat` instead.

## Using it

Drop a PDF on the left, give the book a title (it becomes the name of your Word file), and press Revive book. Pages appear as they finish. Click a page number to see the scan next to its text, press E or the pencil to correct it, and Ctrl+S to save. The Download Word button is always one click away.

Command line, for batch work:

```
.venv\Scripts\python.exe app.py --cli "D:\Books\book.pdf" --title "ಕಾವ್ಯಮಂಜರಿ" --trim crown_1_8
```

## Honest limits

No OCR is perfect on century-old print. Expect to proofread, especially Sanskrit technical terms, page numbers and the archaic letters ಱ and ೞ, which Tesseract reads poorly. The hand-correction view exists for exactly this. Gemma 4 E2B is a small model; it fixes spacing and obvious slips, not scholarship.

The print-ready PDF needs MiKTeX (`winget install MiKTeX.MiKTeX`). Without it you still get the LaTeX source and a fully formatted Word file.

## Troubleshooting

- "Pampa is already running": close the other Pampa window, then start it again.
- "No module named triton": you are running an old copy. `run_pampa.bat` sets `USE_HUB_KERNELS=NO`, which avoids it.
- The page says IndicOCR is not found: check that `models\indic-ocr\indic_ocr.py` exists, or run `get_indic_ocr.bat` again.
- Everything is slow: the first page loads the models into memory. Later pages are faster.

## Contributors

- [RSNK21](https://github.com/RSNK21)
- [Tejas H Badala (indragopa)](https://github.com/indragopa)

## Credits and licences

Pampa's own code is released under the MIT License (see `LICENSE`).


Pampa stands on other people's work, starting with Ashok Viswanadha's Pothana, which inspired it. See `THIRD_PARTY_NOTICES.md` for the details, including the conditions of the IndicOCR licence, which does not allow hosting it as a service for others without written permission from Bodhan AI.
