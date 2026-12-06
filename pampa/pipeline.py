"""End-to-end streaming orchestrator for Pampa (ಪಂಪ) book revival jobs."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional

from pampa.config import PipelineConfig, get_process_ram_mb
from pampa.dictionary import KannadaDictionary, RareWordHit, merge_glossary_hits
from pampa.exporters import BookPageData, ExportBundle, export_all_formats
from pampa.ocr import IndicOCREngine
from pampa.proofreader import GemmaProofreader
from pampa.scanner import get_pdf_page_count, parse_page_range, process_pdf_page


@dataclass
class JobResult:
    """Complete result of a Pampa book revival run."""

    job_id: str
    pdf_path: Path
    work_dir: Path
    pages: List[BookPageData]
    glossary: List[RareWordHit]
    exports: ExportBundle
    elapsed_sec: float
    peak_ram_mb: float
    ocr_backend: str
    proofread_backend: str


def run_book_pipeline(
    pdf_path: Path,
    work_dir: Path,
    config: PipelineConfig,
    job_id: str = "cli",
    emit: Optional[Callable[[Dict[str, object]], None]] = None,
) -> JobResult:
    """Execute the full 100% local Kannada book revival pipeline and emit live SSE events."""
    t_start = time.perf_counter()
    work_dir.mkdir(parents=True, exist_ok=True)
    peak_ram = get_process_ram_mb()

    def send(event: Dict[str, object]) -> None:
        nonlocal peak_ram
        ram = get_process_ram_mb()
        if ram > peak_ram:
            peak_ram = ram
        event["ram_mb"] = ram
        event["peak_ram_mb"] = peak_ram
        if emit:
            emit(event)

    total_pdf_pages = get_pdf_page_count(pdf_path)
    target_pages = parse_page_range(config.page_range, total_pdf_pages)

    ocr_engine = IndicOCREngine(
        backend=config.ocr_backend,
        model_id=config.ocr_model,
        llama_server_url=config.llama_server_url,
    )
    proofreader = GemmaProofreader(
        backend=config.proofread_backend,
        model=config.proofread_model,
        ollama_url=config.ollama_url,
        llama_server_url=config.llama_server_url,
        gguf_path=config.gemma_gguf_path,
    )
    dictionary = KannadaDictionary(config.dict_path)

    ocr_backend_name = ocr_engine.resolve_backend()
    proof_backend_name = proofreader.resolve_backend()

    from pampa import jobstore

    jobstore.update_meta(
        work_dir,
        status="running",
        total_pages=len(target_pages),
        page_numbers=target_pages,
        ocr_backend=ocr_backend_name,
        proofread_backend=proof_backend_name,
        **{k: v for k, v in {
            "book_title": config.book_title,
            "book_author": config.book_author,
            "trim_size": config.trim_size,
            "kannada_font": config.kannada_font,
            "kannada_numerals": config.kannada_numerals,
            "include_glossary": config.include_glossary,
        }.items() if k not in jobstore.read_meta(work_dir)},
    )

    send(
        {
            "type": "job_start",
            "job_id": job_id,
            "total_pages": len(target_pages),
            "page_numbers": target_pages,
            "ocr_backend": ocr_backend_name,
            "proofread_backend": proof_backend_name,
            "dict_stats": dictionary.stats(),
        }
    )

    assembled_pages: List[BookPageData] = []
    all_rare_hits: List[RareWordHit] = []

    try:
        for idx, pno in enumerate(target_pages, start=1):
            # --- Stage 1: 350 DPI Scan Cleanup & Vintage Portrait Extraction ---
            send(
                {
                    "type": "stage",
                    "page": pno,
                    "progress_idx": idx,
                    "total": len(target_pages),
                    "stage": "scan_cleanup",
                    "message": f"ಪುಟ {pno}: 350 DPI rendering, deskewing & portrait extraction…",
                }
            )
            scanned = process_pdf_page(
                pdf_path=pdf_path,
                page_number=pno,
                work_dir=work_dir,
                dpi=config.dpi,
                deskew=config.deskew,
                denoise=config.denoise,
                extract_portraits=config.extract_portraits,
            )

            send(
                {
                    "type": "scan_ready",
                    "page": pno,
                    "skew_angle_deg": scanned.skew_angle_deg,
                    "raw_url": f"/api/jobs/{job_id}/files/raw_pages/{scanned.raw_image_path.name}",
                    "clean_url": f"/api/jobs/{job_id}/files/clean_pages/{scanned.cleaned_image_path.name}",
                    "portraits": [
                        {
                            "index": pt.index,
                            "url": f"/api/jobs/{job_id}/files/portraits/{pt.file_path.name}",
                            "width": pt.width,
                            "height": pt.height,
                            "caption": pt.caption_hint,
                        }
                        for pt in scanned.portraits
                    ],
                }
            )

            # --- Stage 2: IndicOCR (0.8B) ---
            send(
                {
                    "type": "stage",
                    "page": pno,
                    "progress_idx": idx,
                    "total": len(target_pages),
                    "stage": "ocr",
                    "message": f"ಪುಟ {pno}: Running IndicOCR ({ocr_backend_name}) preserving verses & ಱ/ೞ…",
                }
            )
            ocr_res = ocr_engine.recognize_page(scanned.cleaned_image_path, page_number=pno)

            # --- Stage 3: Gemma 4 (E2B) Proofreader + Full Diff Audit Log ---
            send(
                {
                    "type": "stage",
                    "page": pno,
                    "progress_idx": idx,
                    "total": len(target_pages),
                    "stage": "proofread",
                    "message": f"ಪುಟ {pno}: Proofreading with Gemma 4 ({proof_backend_name}) & auditing diffs…",
                }
            )
            proof_res = proofreader.proofread_page(ocr_res.raw_text, page_number=pno)

            # --- Stage 4: Live Rare Word Spotlight ---
            rare_hits = dictionary.spotlight_page(
                proof_res.cleaned_text,
                page_number=pno,
                max_hits=config.max_spotlight_per_page,
            )
            all_rare_hits.extend(rare_hits)

            page_data = BookPageData(
                page_number=pno,
                text=proof_res.cleaned_text,
                portraits=scanned.portraits,
                rare_words=rare_hits,
                proofread=proof_res,
            )
            assembled_pages.append(page_data)

            page_event = (
                {
                    "type": "page_complete",
                    "page": pno,
                    "progress_idx": idx,
                    "total": len(target_pages),
                    "ocr_sec": ocr_res.elapsed_sec,
                    "proofread_sec": proof_res.elapsed_sec,
                    "archaic_chars": ocr_res.archaic_chars_found,
                    "raw_text": ocr_res.raw_text,
                    "cleaned_text": proof_res.cleaned_text,
                    "diff_html": proof_res.diff_html,
                    "edit_count": len(proof_res.changes),
                    "changes": [
                        {
                            "index": c.index,
                            "kind": c.kind,
                            "before": c.before,
                            "after": c.after,
                            "reason": c.reason,
                        }
                        for c in proof_res.changes
                    ],
                    "rare_words": [
                        {
                            "word": h.word,
                            "headword": h.headword,
                            "transliteration": h.transliteration,
                            "meaning": h.meaning,
                            "source": h.source,
                            "pos": h.pos,
                            "is_archaic": h.is_archaic,
                            "archaic_chars": h.archaic_chars,
                            "page": pno,
                        }
                        for h in rare_hits
                    ],
                }
            )
            page_event["raw_url"] = f"/api/jobs/{job_id}/files/raw_pages/{scanned.raw_image_path.name}"
            page_event["clean_url"] = f"/api/jobs/{job_id}/files/clean_pages/{scanned.cleaned_image_path.name}"
            page_event["skew_angle_deg"] = scanned.skew_angle_deg
            page_event["ocr_backend"] = ocr_res.backend_used
            page_event["proofread_backend"] = proof_res.backend_used
            page_event["portraits"] = [
                {
                    "index": pt.index,
                    "file": pt.file_path.name,
                    "url": f"/api/jobs/{job_id}/files/portraits/{pt.file_path.name}",
                    "width": pt.width,
                    "height": pt.height,
                    "caption": pt.caption_hint,
                }
                for pt in scanned.portraits
            ]
            jobstore.save_page(work_dir, {k: v for k, v in page_event.items() if k != "type"})
            send(page_event)

        # Free OCR memory before final typesetting
        ocr_engine.unload()

        # --- Stage 5: One-Click Outputs (LuaLaTeX PDF, DOCX, MD, TXT, Audit JSON) ---
        glossary = merge_glossary_hits(all_rare_hits)
        send(
            {
                "type": "stage",
                "page": target_pages[-1] if target_pages else 1,
                "progress_idx": len(target_pages),
                "total": len(target_pages),
                "stage": "export",
                "message": "Typesetting 6×9 LuaLaTeX PDF, editable .docx, Markdown, TXT & clickable glossary…",
            }
        )

        export_dir = work_dir / "exports"
        bundle = export_all_formats(
            pages=assembled_pages,
            glossary=glossary,
            output_dir=export_dir,
            book_title=config.book_title,
            book_author=config.book_author,
            trim_size=config.trim_size,
            kannada_font=config.kannada_font,
            kannada_numerals=config.kannada_numerals,
            include_glossary=config.include_glossary,
        )

        elapsed_total = round(time.perf_counter() - t_start, 2)
        jobstore.update_meta(work_dir, status="done", elapsed_sec=elapsed_total, glossary_count=len(glossary))
        send(
            {
                "type": "job_complete",
                "job_id": job_id,
                "elapsed_sec": elapsed_total,
                "glossary_count": len(glossary),
                "pdf_compiled": bundle.pdf_compiled,
                "pdf_note": bundle.pdf_log_excerpt if not bundle.pdf_compiled else "0 missing glyphs",
                "downloads": {
                    "pdf": f"/api/jobs/{job_id}/files/exports/{bundle.pdf_path.name}" if bundle.pdf_path else "",
                    "tex": f"/api/jobs/{job_id}/files/exports/{bundle.tex_path.name}",
                    "docx": f"/api/jobs/{job_id}/files/exports/{bundle.docx_path.name}",
                    "md": f"/api/jobs/{job_id}/files/exports/{bundle.md_path.name}",
                    "txt": f"/api/jobs/{job_id}/files/exports/{bundle.txt_path.name}",
                    "audit": f"/api/jobs/{job_id}/files/exports/{bundle.audit_json_path.name}",
                },
            }
        )

        return JobResult(
            job_id=job_id,
            pdf_path=pdf_path,
            work_dir=work_dir,
            pages=assembled_pages,
            glossary=glossary,
            exports=bundle,
            elapsed_sec=elapsed_total,
            peak_ram_mb=peak_ram,
            ocr_backend=ocr_backend_name,
            proofread_backend=proof_backend_name,
        )
    finally:
        dictionary.close()
        ocr_engine.unload()
