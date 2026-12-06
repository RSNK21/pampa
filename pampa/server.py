"""FastAPI + SSE local web server for Pampa (ಪಂಪ) on Windows."""

from __future__ import annotations

import asyncio
import json
import queue
import threading
import time
import uuid
from pathlib import Path
from typing import Dict, Optional

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse

from pampa import __app_name__, __version__, jobstore
from pampa.config import (
    DEFAULT_DICT_PATH,
    FONTS_DIR,
    JOBS_DIR,
    TRIM_SIZES,
    PipelineConfig,
    detect_windows_environment,
)
from pampa.dictionary import KannadaDictionary
from pampa.pipeline import run_book_pipeline
from pampa.sample_generator import create_sample_vintage_pdf

WEB_DIR = Path(__file__).resolve().parent / "web"

app = FastAPI(title="Pampa (ಪಂಪ) — Local Kannada Book Revival", version=__version__)

# In-memory job event queues for live SSE streaming
_JOB_QUEUES: Dict[str, "queue.Queue[Optional[Dict[str, object]]]"] = {}
_RUNNING: set = set()
_EXPORT_LOCK = threading.Lock()


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _job_dir_or_404(job_id: str) -> Path:
    d = jobstore.find_job_dir(JOBS_DIR, job_id)
    if d is None:
        raise HTTPException(status_code=404, detail="Book not found")
    return d


def _start_job_thread(job_id: str, pdf_path: Path, config: PipelineConfig) -> None:
    q: "queue.Queue[Optional[Dict[str, object]]]" = queue.Queue()
    _JOB_QUEUES[job_id] = q
    _RUNNING.add(job_id)
    work_dir = JOBS_DIR / job_id

    def emit(evt: Dict[str, object]) -> None:
        q.put(evt)

    def worker() -> None:
        try:
            run_book_pipeline(pdf_path=pdf_path, work_dir=work_dir, config=config, job_id=job_id, emit=emit)
        except Exception as exc:
            jobstore.update_meta(work_dir, status="error", error=str(exc))
            q.put({"type": "error", "message": str(exc)})
        finally:
            _RUNNING.discard(job_id)
            q.put(None)

    threading.Thread(target=worker, daemon=True).start()


def _settings_meta(**kw: object) -> Dict[str, object]:
    return {"created": _now(), "status": "queued", **kw}


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    html_file = WEB_DIR / "index.html"
    return HTMLResponse(html_file.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


@app.get("/fonts/{name}")
async def serve_font(name: str) -> FileResponse:
    target = (FONTS_DIR / Path(name).name).resolve()
    if target.suffix.lower() not in (".ttf", ".otf", ".woff2") or not target.exists():
        raise HTTPException(status_code=404, detail="Font not found")
    return FileResponse(str(target), headers={"Cache-Control": "max-age=86400"})


@app.get("/api/status")
async def api_status() -> JSONResponse:
    env = detect_windows_environment()
    d_stats = KannadaDictionary(DEFAULT_DICT_PATH).stats() if DEFAULT_DICT_PATH.exists() else {}

    ocr = "none"
    try:
        from pampa.ocr import IndicOCREngine

        ocr = IndicOCREngine().resolve_backend()
    except Exception:
        pass
    proof = "rules"
    try:
        from pampa.proofreader import GemmaProofreader

        proof = GemmaProofreader().resolve_backend()
    except Exception:
        pass

    return JSONResponse(
        {
            "app": __app_name__,
            "version": __version__,
            "environment": env,
            "dictionary": d_stats,
            "ocr_backend": ocr,
            "proofread_backend": proof,
            "trim_sizes": {k: v[2] for k, v in TRIM_SIZES.items()},
        }
    )


@app.get("/api/dictionary/search")
async def api_dict_search(q: str = "", limit: int = 20) -> JSONResponse:
    if not DEFAULT_DICT_PATH.exists():
        return JSONResponse({"results": [], "error": "Dictionary DB not built yet."})
    kd = KannadaDictionary(DEFAULT_DICT_PATH)
    try:
        return JSONResponse({"results": kd.search(q, limit=min(limit, 50))})
    finally:
        kd.close()


@app.post("/api/jobs/upload")
async def api_upload_job(
    file: UploadFile = File(...),
    book_title: str = Form("ಪುನರುಜ್ಜೀವಿತ ಕನ್ನಡ ಗ್ರಂಥ"),
    book_author: str = Form(""),
    trim_size: str = Form("6x9"),
    kannada_font: str = Form("Noto Serif Kannada"),
    dpi: int = Form(350),
    ocr_backend: str = Form("auto"),
    proofread_backend: str = Form("auto"),
    page_range: str = Form(""),
    kannada_numerals: bool = Form(True),
    include_glossary: bool = Form(True),
) -> JSONResponse:
    job_id = uuid.uuid4().hex[:10]
    work_dir = JOBS_DIR / job_id
    work_dir.mkdir(parents=True, exist_ok=True)

    pdf_path = work_dir / "input.pdf"
    pdf_path.write_bytes(await file.read())

    cfg = PipelineConfig(
        dpi=max(150, min(600, int(dpi))),
        ocr_backend=ocr_backend,
        proofread_backend=proofread_backend,
        book_title=book_title or "ಪುನರುಜ್ಜೀವಿತ ಕನ್ನಡ ಗ್ರಂಥ",
        book_author=book_author,
        trim_size=trim_size if trim_size in TRIM_SIZES else "6x9",
        kannada_font=kannada_font,
        kannada_numerals=kannada_numerals,
        include_glossary=include_glossary,
        page_range=page_range,
    )
    jobstore.update_meta(
        work_dir,
        **_settings_meta(
            source_name=file.filename or "input.pdf",
            book_title=cfg.book_title,
            book_author=cfg.book_author,
            trim_size=cfg.trim_size,
            kannada_font=cfg.kannada_font,
            kannada_numerals=cfg.kannada_numerals,
            include_glossary=cfg.include_glossary,
            page_range=page_range,
            ocr_choice=ocr_backend,
            proofread_choice=proofread_backend,
        ),
    )
    _start_job_thread(job_id, pdf_path, cfg)
    return JSONResponse({"job_id": job_id})


@app.post("/api/jobs/demo")
async def api_demo_job(
    book_title: str = Form("ಪೞೆಗನ್ನಡ ಕಾವ್ಯ ಸಂಗ್ರಹ (೧೯೦೮)"),
    book_author: str = Form("ಮೈಸೂರು ಪ್ರಾಚ್ಯವಿದ್ಯಾ ಸಂಶೋಧನಾಲಯ"),
    trim_size: str = Form("6x9"),
    kannada_font: str = Form("Noto Serif Kannada"),
) -> JSONResponse:
    job_id = "demo_" + uuid.uuid4().hex[:6]
    work_dir = JOBS_DIR / job_id
    work_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = create_sample_vintage_pdf(work_dir / "sample_1908_kannada.pdf")

    cfg = PipelineConfig(
        dpi=250,
        ocr_backend="demo",
        proofread_backend="auto",
        book_title=book_title,
        book_author=book_author,
        trim_size=trim_size if trim_size in TRIM_SIZES else "6x9",
        kannada_font=kannada_font,
        kannada_numerals=True,
        include_glossary=True,
    )
    jobstore.update_meta(
        work_dir,
        **_settings_meta(
            source_name="Sample scan (demo)",
            book_title=book_title,
            book_author=book_author,
            trim_size=cfg.trim_size,
            kannada_font=kannada_font,
            kannada_numerals=True,
            include_glossary=True,
            demo=True,
        ),
    )
    _start_job_thread(job_id, pdf_path, cfg)
    return JSONResponse({"job_id": job_id})


@app.get("/api/jobs")
async def api_list_jobs() -> JSONResponse:
    items = []
    if JOBS_DIR.exists():
        for d in JOBS_DIR.iterdir():
            if d.is_dir() and jobstore.valid_job_id(d.name) and not d.name.startswith("cli_"):
                try:
                    items.append(jobstore.job_summary(d, running=d.name in _RUNNING))
                except Exception:
                    continue
    items.sort(key=lambda j: str(j.get("created", "")), reverse=True)
    return JSONResponse({"jobs": items})


@app.get("/api/jobs/{job_id}")
async def api_get_job(job_id: str) -> JSONResponse:
    d = _job_dir_or_404(job_id)
    summary = jobstore.job_summary(d, running=job_id in _RUNNING)
    pages = jobstore.load_pages(d)
    finals = {}
    exp = d / "exports"
    for key, name in (("tex", "pampa_revived_book.tex"), ("pdf", "pampa_revived_book.pdf"),
                      ("audit", "pampa_revived_book_diff_audit.json")):
        if (exp / name).exists():
            finals[key] = f"/api/jobs/{job_id}/files/exports/{name}"
    return JSONResponse({"job": summary, "meta": jobstore.read_meta(d), "pages": pages, "finals": finals})


@app.put("/api/jobs/{job_id}/pages/{page_number}")
async def api_save_page(job_id: str, page_number: int, payload: Dict[str, str] = Body(...)) -> JSONResponse:
    d = _job_dir_or_404(job_id)
    text = payload.get("text")
    if text is None:
        raise HTTPException(status_code=400, detail="Missing text")
    try:
        page = jobstore.update_page_text(d, page_number, text)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Page not found")
    return JSONResponse({"ok": True, "edited": page.get("edited", False), "edited_at": page.get("edited_at")})


@app.post("/api/jobs/{job_id}/pages/{page_number}/revert")
async def api_revert_page(job_id: str, page_number: int) -> JSONResponse:
    d = _job_dir_or_404(job_id)
    path = d / jobstore.PAGES_DIR / f"page_{page_number:04d}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Page not found")
    page = json.loads(path.read_text(encoding="utf-8"))
    original = page.get("machine_text", page.get("cleaned_text", ""))
    jobstore.update_page_text(d, page_number, str(original))
    return JSONResponse({"ok": True, "text": original})


@app.get("/api/jobs/{job_id}/export/{fmt}")
async def api_export(job_id: str, fmt: str) -> FileResponse:
    d = _job_dir_or_404(job_id)
    if fmt not in ("docx", "md", "txt"):
        raise HTTPException(status_code=400, detail="Format must be docx, md or txt")
    try:
        with _EXPORT_LOCK:
            path = await asyncio.to_thread(jobstore.build_export, d, fmt)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    summary = jobstore.job_summary(d, running=job_id in _RUNNING)
    stem = jobstore.safe_file_stem(str(summary["title"]))
    done, total = summary["pages_done"], summary["total_pages"]
    if summary["status"] != "done" and done != total:
        stem += f" (pages so far {done} of {total})"
    return FileResponse(str(path), filename=f"{stem}.{fmt}", headers={"Cache-Control": "no-store"})


@app.get("/api/jobs/{job_id}/stream")
async def api_stream_job(job_id: str) -> StreamingResponse:
    if job_id not in _JOB_QUEUES:
        raise HTTPException(status_code=404, detail="Job not found")

    q = _JOB_QUEUES[job_id]

    async def event_gen():
        while True:
            item = await asyncio.to_thread(q.get)
            if item is None:
                yield "data: {\"type\": \"stream_end\"}\n\n"
                break
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@app.get("/api/jobs/{job_id}/files/{subdir}/{filename}")
async def api_serve_job_file(job_id: str, subdir: str, filename: str) -> FileResponse:
    if subdir not in ("raw_pages", "clean_pages", "portraits", "exports"):
        raise HTTPException(status_code=403, detail="Invalid directory")
    d = _job_dir_or_404(job_id)
    safe_name = Path(filename).name
    target = (d / subdir / safe_name).resolve()
    if not target.exists() or not str(target).startswith(str(d.resolve())):
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(str(target), filename=safe_name)
