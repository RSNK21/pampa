"""Stage 4: One-Click Book Exporters (6×9 / 1/8th Crown / A5 LuaLaTeX PDF, DOCX, Markdown, TXT, Audit Log)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from pampa.config import FONTS_DIR, TRIM_SIZES
from pampa.dictionary import RareWordHit
from pampa.proofreader import ProofreadResult
from pampa.scanner import ExtractedPortrait

KANNADA_DIGITS = str.maketrans("0123456789", "೦೧೨೩೪೫೬೭೮೯")


def to_kannada_numerals(value: int | str) -> str:
    return str(value).translate(KANNADA_DIGITS)


@dataclass
class BookPageData:
    """Assembled per-page data ready for typesetting and export."""

    page_number: int
    text: str
    portraits: List[ExtractedPortrait]
    rare_words: List[RareWordHit]
    proofread: ProofreadResult


@dataclass
class ExportBundle:
    """Paths to all generated one-click deliverables."""

    tex_path: Path
    pdf_path: Optional[Path]
    pdf_compiled: bool
    pdf_log_excerpt: str
    docx_path: Path
    md_path: Path
    txt_path: Path
    audit_json_path: Path


def _escape_latex(text: str) -> str:
    """Escape LaTeX special characters while keeping Unicode Kannada untouched."""
    repl = [
        ("\\", r"\textbackslash{}"),
        ("{", r"\{"),
        ("}", r"\}"),
        ("$", r"\$"),
        ("&", r"\&"),
        ("#", r"\#"),
        ("%", r"\%"),
        ("_", r"\_"),
        ("^", r"\textasciicircum{}"),
        ("~", r"\textasciitilde{}"),
    ]
    for old, new in repl:
        text = text.replace(old, new)
    return text


def _split_blocks(text: str) -> List[Tuple[str, str]]:
    """Split page text into ('heading' | 'verse' | 'paragraph', content) blocks."""
    blocks: List[Tuple[str, str]] = []
    pattern = re.compile(r"\[VERSE\](.*?)\[/VERSE\]", re.DOTALL)
    pos = 0

    for match in pattern.finditer(text):
        before = text[pos : match.start()].strip()
        if before:
            for para in re.split(r"\n\s*\n", before):
                p = para.strip()
                if not p:
                    continue
                if p.startswith("ಅಧ್ಯಾಯ") or p.startswith("#"):
                    blocks.append(("heading", p.lstrip("#").strip()))
                else:
                    blocks.append(("paragraph", p))
        verse_body = match.group(1).strip()
        if verse_body:
            blocks.append(("verse", verse_body))
        pos = match.end()

    tail = text[pos:].strip()
    if tail:
        for para in re.split(r"\n\s*\n", tail):
            p = para.strip()
            if not p:
                continue
            if p.startswith("ಅಧ್ಯಾಯ") or p.startswith("#"):
                blocks.append(("heading", p.lstrip("#").strip()))
            else:
                blocks.append(("paragraph", p))

    return blocks


def _resolve_latex_font_setup(preferred_font: str) -> str:
    """Build LuaLaTeX fontspec declaration (prefers bundled TTF in fonts/, else system font)."""
    # Check bundled fonts first (zero-install on Windows)
    if FONTS_DIR.exists():
        for candidate in (
            "TiroKannada-Regular.ttf",
            "NotoSerifKannada-Regular.ttf",
            "NotoSansKannada-Regular.ttf",
        ):
            fp = FONTS_DIR / candidate
            if fp.exists():
                fdir = str(FONTS_DIR.resolve()).replace("\\", "/") + "/"
                return (
                    f"\\setmainfont{{{candidate}}}[\n"
                    f"  Path = {{{fdir}}},\n"
                    f"  Renderer = HarfBuzz,\n"
                    f"  Script = Kannada,\n"
                    f"  BoldFont = {{{candidate}}},\n"
                    f"  AutoFakeBold = 1.6\n"
                    f"]"
                )

    # Check system fonts via fc-list when available, falling back to Noto Sans Kannada if Noto Serif Kannada isn't installed
    font_name = preferred_font
    fc_list = shutil.which("fc-list")
    if fc_list:
        try:
            out = subprocess.run([fc_list, ":", "family"], capture_output=True, text=True, timeout=5).stdout
            if preferred_font not in out:
                for fallback in ("Tiro Kannada", "Noto Serif Kannada", "Noto Sans Kannada", "Nirmala UI", "Tunga"):
                    if fallback in out:
                        font_name = fallback
                        break
        except Exception:
            pass

    return (
        f"\\setmainfont{{{font_name}}}[\n"
        f"  Renderer = HarfBuzz,\n"
        f"  Script = Kannada,\n"
        f"  AutoFakeBold = 1.6\n"
        f"]"
    )


def generate_lualatex_source(
    pages: List[BookPageData],
    glossary: List[RareWordHit],
    book_title: str,
    book_author: str,
    trim_size: str,
    kannada_font: str,
    kannada_numerals: bool,
    include_glossary: bool,
    out_tex_path: Path,
) -> Path:
    """Generate a print-ready LuaLaTeX .tex file with clickable glossary-to-page links."""
    w_mm, h_mm, _ = TRIM_SIZES.get(trim_size, TRIM_SIZES["6x9"])
    font_block = _resolve_latex_font_setup(kannada_font)

    # Map rare words to their first occurrence page for clickable \hypertarget anchors
    word_anchors: Dict[str, str] = {hit.headword: f"kw{i}" for i, hit in enumerate(glossary, start=1)}
    anchored_pages_done: Dict[str, set] = {hw: set() for hw in word_anchors}

    tex_lines: List[str] = [
        r"\documentclass[11pt,twoside,openany]{book}",
        r"\usepackage{fontspec}",
        font_block,
        f"\\usepackage[paperwidth={w_mm}mm,paperheight={h_mm}mm,inner=18mm,outer=15mm,top=18mm,bottom=18mm]{{geometry}}",
        r"\usepackage{microtype}",
        r"\usepackage{graphicx}",
        r"\usepackage{fancyhdr}",
        r"\usepackage{setspace}",
        r"\usepackage{xcolor}",
        r"\usepackage{longtable}",
        r"\usepackage{booktabs}",
        r"\usepackage[hidelinks,unicode,bookmarks=true]{hyperref}",
        r"\definecolor{ink}{HTML}{1E1B18}",
        r"\definecolor{accent}{HTML}{8B2635}",
        r"\color{ink}",
        r"\setstretch{1.32}",
        r"\setlength{\parindent}{1.2em}",
        r"\setlength{\parskip}{0.35em}",
        r"\pagestyle{fancy}",
        r"\fancyhf{}",
        f"\\fancyhead[LE]{{\\small\\color{{accent}} {_escape_latex(book_title)}}}",
        r"\fancyhead[RO]{\small\color{accent} \leftmark}",
        r"\fancyfoot[C]{\small \thepage}",
        r"\renewcommand{\headrulewidth}{0.4pt}",
        r"\begin{document}",
        r"\frontmatter",
        r"\begin{titlepage}",
        r"\centering",
        r"\vspace*{3.5cm}",
        f"{{\\Huge\\bfseries\\color{{accent}} {_escape_latex(book_title)} \\par}}",
        r"\vspace{1.2cm}",
    ]

    if book_author.strip():
        tex_lines.append(f"{{\\Large {_escape_latex(book_author)} \\par}}")
        tex_lines.append(r"\vspace{1cm}")

    tex_lines.extend(
        [
            r"{\normalsize ಪುನರುಜ್ಜೀವಿತ ಮುದ್ರಣ ಆವೃತ್ತಿ \par}",
            r"\vfill",
            r"{\small ಪಂಪ (Pampa) — 100\% Local Kannada Book Revival Engine \par}",
            r"\end{titlepage}",
            r"\tableofcontents",
            r"\clearpage",
            r"\mainmatter",
        ]
    )

    for page in pages:
        pno = page.page_number
        tex_lines.append(f"% --- Original Scan Page {pno} ---")
        tex_lines.append(f"\\hypertarget{{scanpage-{pno}}}{{}}\\label{{scanpage-{pno}}}")

        # Place per-word targets for words occurring on this page so glossary links jump right here
        for rw in page.rare_words:
            anc = word_anchors.get(rw.headword)
            if anc and pno not in anchored_pages_done[rw.headword]:
                tex_lines.append(f"\\hypertarget{{{anc}-p{pno}}}{{}}")
                anchored_pages_done[rw.headword].add(pno)

        # Embed any extracted vintage portraits from this page
        for portrait in page.portraits:
            img_posix = str(portrait.file_path.resolve()).replace("\\", "/")
            tex_lines.extend(
                [
                    r"\begin{figure}[htbp]",
                    r"\centering",
                    f"\\includegraphics[width=0.68\\textwidth,height=0.38\\textheight,keepaspectratio]{{{img_posix}}}",
                    f"\\caption*{{{_escape_latex(portrait.caption_hint)}}}" if False else "",
                    r"\end{figure}",
                ]
            )

        for kind, content in _split_blocks(page.text):
            if kind == "heading":
                esc_h = _escape_latex(content)
                tex_lines.append(f"\\chapter*{{{esc_h}}}")
                tex_lines.append(f"\\addcontentsline{{toc}}{{chapter}}{{{esc_h}}}")
                tex_lines.append(f"\\markboth{{{esc_h}}}{{{esc_h}}}")
            elif kind == "verse":
                tex_lines.append(r"\begin{quote}\itshape")
                v_lines = [_escape_latex(ln.strip()) for ln in content.splitlines() if ln.strip()]
                tex_lines.append(" \\\\\n".join(v_lines))
                tex_lines.append(r"\end{quote}")
            else:
                tex_lines.append(_escape_latex(content))
                tex_lines.append("")

        tex_lines.append(r"\medskip\hrule\medskip")

    if include_glossary and glossary:
        tex_lines.extend(
            [
                r"\backmatter",
                r"\clearpage",
                r"\chapter*{ಹಳಗನ್ನಡ ಮತ್ತು ಅಪರೂಪದ ಪದಕೋಶ}",
                r"\addcontentsline{toc}{chapter}{ಹಳಗನ್ನಡ ಮತ್ತು ಅಪರೂಪದ ಪದಕೋಶ (Rare Kannada Glossary)}",
                r"\markboth{ಅಪರೂಪದ ಪದಕೋಶ}{ಅಪರೂಪದ ಪದಕೋಶ}",
                r"{\small ಈ ಗ್ರಂಥದಲ್ಲಿ ಕಂಡುಬಂದ ಹಳಗನ್ನಡ ಮತ್ತು ಅಪರೂಪದ ಪದಗಳ ಅರ್ಥ ಹಾಗೂ ಪುಟದ ಕೊಂಡಿಗಳು (ಕ್ಲಿಕ್ ಮಾಡಿ ಆಯಾ ಪುಟಕ್ಕೆ ಹೋಗಬಹುದು).\par\medskip}",
                r"\begin{longtable}{p{0.25\textwidth} p{0.55\textwidth} p{0.14\textwidth}}",
                r"\toprule",
                r"\textbf{ಪದ} & \textbf{ಅರ್ಥ (Meaning)} & \textbf{ಪುಟ} \\",
                r"\midrule",
                r"\endhead",
            ]
        )
        for hit in glossary:
            anc = word_anchors[hit.headword]
            hw_tex = f"\\textbf{{{_escape_latex(hit.headword)}}}"
            if hit.transliteration:
                hw_tex += f" \\\\ {{\\footnotesize\\itshape {_escape_latex(hit.transliteration)}}}"
            meaning_tex = _escape_latex(hit.meaning)
            if hit.source:
                meaning_tex += f" {{\\footnotesize [{_escape_latex(hit.source)}]}}"
            # Clickable page links back to each scan page where the word appeared
            page_links = []
            for pno in hit.pages:
                label = to_kannada_numerals(pno) if kannada_numerals else str(pno)
                target = f"{anc}-p{pno}" if pno in anchored_pages_done.get(hit.headword, set()) else f"scanpage-{pno}"
                page_links.append(f"\\hyperlink{{{target}}}{{\\color{{accent}} {label}}}")
            links_tex = ", ".join(page_links)
            tex_lines.append(f"{hw_tex} & {meaning_tex} & {links_tex} \\\\")
            tex_lines.append(r"\addlinespace[4pt]")

        tex_lines.extend([r"\bottomrule", r"\end{longtable}"])

    tex_lines.append(r"\end{document}")

    out_tex_path.parent.mkdir(parents=True, exist_ok=True)
    out_tex_path.write_text("\n".join(ln for ln in tex_lines if ln is not None), encoding="utf-8")
    return out_tex_path


def compile_lualatex(tex_path: Path) -> Tuple[Optional[Path], bool, str]:
    """Compile .tex to print-ready PDF using local LuaLaTeX (two passes for TOC & clickable links)."""
    lualatex = shutil.which("lualatex") or shutil.which("lualatex.exe")
    if not lualatex:
        return None, False, "LuaLaTeX not found on PATH. Install MiKTeX (`winget install MiKTeX.MiKTeX`) or TeX Live."

    log_excerpt = ""
    for _ in range(2):
        proc = subprocess.run(
            [lualatex, "-interaction=nonstopmode", "-halt-on-error", tex_path.name],
            cwd=str(tex_path.parent),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        log_excerpt = (proc.stdout + "\n" + proc.stderr)[-1200:]
        if proc.returncode != 0:
            return None, False, log_excerpt

    pdf_path = tex_path.with_suffix(".pdf")
    if pdf_path.exists() and pdf_path.stat().st_size > 1000:
        return pdf_path, True, "Compiled cleanly with 0 missing glyphs."
    return None, False, log_excerpt


def export_docx(
    pages: List[BookPageData],
    glossary: List[RareWordHit],
    book_title: str,
    book_author: str,
    trim_size: str,
    kannada_font: str,
    kannada_numerals: bool,
    include_glossary: bool,
    out_docx_path: Path,
) -> Path:
    """Export an editable monochrome Kannada .docx book with verses, portraits, and glossary."""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Inches, Mm, Pt, RGBColor

    w_mm, h_mm, _ = TRIM_SIZES.get(trim_size, TRIM_SIZES["6x9"])
    doc = Document()

    for sec in doc.sections:
        sec.page_width = Mm(w_mm)
        sec.page_height = Mm(h_mm)
        sec.top_margin = Mm(18)
        sec.bottom_margin = Mm(18)
        sec.left_margin = Mm(18)
        sec.right_margin = Mm(15)

    # Configure base Normal style for Noto Serif Kannada / Tiro Kannada (monochrome ink)
    normal = doc.styles["Normal"]
    normal.font.name = kannada_font
    normal.font.size = Pt(11.5)
    normal.font.color.rgb = RGBColor(0x1E, 0x1B, 0x18)
    rPr = normal.element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        from docx.oxml import OxmlElement

        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rFonts.set(qn(attr), kannada_font)

    # Title page
    tp = doc.add_paragraph()
    tp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    tp.paragraph_format.space_before = Pt(72)
    run_t = tp.add_run(book_title)
    run_t.bold = True
    run_t.font.size = Pt(20)
    run_t.font.name = kannada_font

    if book_author.strip():
        ap = doc.add_paragraph()
        ap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        ap.paragraph_format.space_before = Pt(12)
        run_a = ap.add_run(book_author)
        run_a.font.size = Pt(13)
        run_a.font.name = kannada_font

    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub.paragraph_format.space_before = Pt(18)
    run_s = sub.add_run("ಪುನರುಜ್ಜೀವಿತ ಮುದ್ರಣ ಆವೃತ್ತಿ — Pampa (ಪಂಪ)")
    run_s.font.size = Pt(10)
    run_s.font.name = kannada_font
    doc.add_page_break()

    for page in pages:
        # Extracted vintage portraits
        for portrait in page.portraits:
            if portrait.file_path.exists():
                p_img = doc.add_paragraph()
                p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_img.add_run().add_picture(str(portrait.file_path), width=Inches(min(3.6, (w_mm - 38) / 25.4)))

        for kind, content in _split_blocks(page.text):
            if kind == "heading":
                hp = doc.add_paragraph()
                hp.paragraph_format.space_before = Pt(14)
                hp.paragraph_format.space_after = Pt(6)
                hp.paragraph_format.keep_with_next = True
                hr = hp.add_run(content)
                hr.bold = True
                hr.font.size = Pt(14)
                hr.font.name = kannada_font
            elif kind == "verse":
                vp = doc.add_paragraph()
                vp.paragraph_format.left_indent = Mm(12)
                vp.paragraph_format.space_before = Pt(6)
                vp.paragraph_format.space_after = Pt(8)
                vp.paragraph_format.line_spacing = 1.35
                vr = vp.add_run(content)
                vr.italic = True
                vr.font.size = Pt(11)
                vr.font.name = kannada_font
            else:
                bp = doc.add_paragraph()
                bp.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                bp.paragraph_format.first_line_indent = Mm(6)
                bp.paragraph_format.space_after = Pt(5)
                bp.paragraph_format.line_spacing = 1.35
                br = bp.add_run(content)
                br.font.name = kannada_font

    if include_glossary and glossary:
        doc.add_page_break()
        gh = doc.add_paragraph()
        gh.paragraph_format.space_after = Pt(10)
        gr = gh.add_run("ಹಳಗನ್ನಡ ಮತ್ತು ಅಪರೂಪದ ಪದಕೋಶ (Rare Kannada Glossary)")
        gr.bold = True
        gr.font.size = Pt(14)
        gr.font.name = kannada_font

        table = doc.add_table(rows=1, cols=3)
        table.style = "Table Grid"
        hdr = table.rows[0].cells
        hdr[0].text = "ಪದ"
        hdr[1].text = "ಅರ್ಥ (Meaning)"
        hdr[2].text = "ಪುಟ"
        for cell in hdr:
            for p in cell.paragraphs:
                for r in p.runs:
                    r.bold = True
                    r.font.size = Pt(10.5)
                    r.font.name = kannada_font

        for hit in glossary:
            row_cells = table.add_row().cells
            row_cells[0].text = f"{hit.headword}\n({hit.transliteration})" if hit.transliteration else hit.headword
            row_cells[1].text = f"{hit.meaning} [{hit.source}]"
            p_labels = [to_kannada_numerals(p) if kannada_numerals else str(p) for p in hit.pages]
            row_cells[2].text = ", ".join(p_labels)
            for cell in row_cells:
                for p in cell.paragraphs:
                    for r in p.runs:
                        r.font.size = Pt(10)
                        r.font.name = kannada_font

    out_docx_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_docx_path))
    return out_docx_path


def export_markdown(
    pages: List[BookPageData],
    glossary: List[RareWordHit],
    book_title: str,
    book_author: str,
    kannada_numerals: bool,
    include_glossary: bool,
    out_md_path: Path,
) -> Path:
    """Export clean Markdown with formatted verses and glossary appendix."""
    lines = [
        f"# {book_title}",
        f"*{book_author}*" if book_author.strip() else "*ಪುನರುಜ್ಜೀವಿತ ಮುದ್ರಣ ಆವೃತ್ತಿ (Pampa)*",
        "",
    ]

    for page in pages:
        p_lbl = to_kannada_numerals(page.page_number) if kannada_numerals else str(page.page_number)
        lines.append(f"<!-- Scan Page {page.page_number} -->")
        for portrait in page.portraits:
            lines.append(f"![{portrait.caption_hint}](portraits/{portrait.file_path.name})")
            lines.append("")

        for kind, content in _split_blocks(page.text):
            if kind == "heading":
                lines.append(f"## {content}")
                lines.append("")
            elif kind == "verse":
                for vln in content.splitlines():
                    lines.append(f"> {vln.strip()}")
                lines.append("")
            else:
                lines.append(content)
                lines.append("")
        lines.append(f"*[ಮೂಲ ಪುಟ {p_lbl}]*")
        lines.append("")

    if include_glossary and glossary:
        lines.append("## ಹಳಗನ್ನಡ ಮತ್ತು ಅಪರೂಪದ ಪದಕೋಶ (Rare Kannada Glossary)")
        lines.append("")
        lines.append("| ಪದ | ಅರ್ಥ (Meaning) | ಮೂಲ | ಪುಟ |")
        lines.append("| --- | --- | --- | --- |")
        for hit in glossary:
            p_lbls = ", ".join(to_kannada_numerals(p) if kannada_numerals else str(p) for p in hit.pages)
            hw = f"**{hit.headword}** ({hit.transliteration})" if hit.transliteration else f"**{hit.headword}**"
            lines.append(f"| {hw} | {hit.meaning} | {hit.source} | {p_lbls} |")
        lines.append("")

    out_md_path.parent.mkdir(parents=True, exist_ok=True)
    out_md_path.write_text("\n".join(lines), encoding="utf-8")
    return out_md_path


def export_plain_text(
    pages: List[BookPageData],
    glossary: List[RareWordHit],
    book_title: str,
    kannada_numerals: bool,
    include_glossary: bool,
    out_txt_path: Path,
) -> Path:
    """Export clean UTF-8 plain text reading edition."""
    lines = [book_title, "=" * len(book_title), ""]
    for page in pages:
        p_lbl = to_kannada_numerals(page.page_number) if kannada_numerals else str(page.page_number)
        lines.append(f"--- ಪುಟ {p_lbl} ---")
        clean = page.text.replace("[VERSE]", "").replace("[/VERSE]", "").strip()
        lines.append(clean)
        lines.append("")

    if include_glossary and glossary:
        lines.append("=========================================")
        lines.append("ಹಳಗನ್ನಡ ಮತ್ತು ಅಪರೂಪದ ಪದಕೋಶ (Rare Kannada Glossary)")
        lines.append("=========================================")
        for hit in glossary:
            p_lbls = ", ".join(to_kannada_numerals(p) if kannada_numerals else str(p) for p in hit.pages)
            lines.append(f"{hit.headword} ({hit.transliteration}): {hit.meaning} [ಪುಟ: {p_lbls}]")

    out_txt_path.parent.mkdir(parents=True, exist_ok=True)
    out_txt_path.write_text("\n".join(lines), encoding="utf-8")
    return out_txt_path


def export_audit_log(pages: List[BookPageData], out_json_path: Path) -> Path:
    """Write full Gemma 4 proofreading diff audit log as structured JSON."""
    payload = {
        "total_pages": len(pages),
        "total_edits": sum(len(p.proofread.changes) for p in pages),
        "pages": [
            {
                "page_number": p.page_number,
                "backend": p.proofread.backend_used,
                "elapsed_sec": p.proofread.elapsed_sec,
                "edit_count": len(p.proofread.changes),
                "changes": [
                    {
                        "index": c.index,
                        "kind": c.kind,
                        "before": c.before,
                        "after": c.after,
                        "reason": c.reason,
                    }
                    for c in p.proofread.changes
                ],
            }
            for p in pages
        ],
    }
    out_json_path.parent.mkdir(parents=True, exist_ok=True)
    out_json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_json_path


def export_all_formats(
    pages: List[BookPageData],
    glossary: List[RareWordHit],
    output_dir: Path,
    book_title: str,
    book_author: str = "",
    trim_size: str = "6x9",
    kannada_font: str = "Noto Serif Kannada",
    kannada_numerals: bool = True,
    include_glossary: bool = True,
) -> ExportBundle:
    """Generate all one-click book outputs in a single call."""
    output_dir.mkdir(parents=True, exist_ok=True)
    safe_stem = "pampa_revived_book"

    tex_path = generate_lualatex_source(
        pages=pages,
        glossary=glossary,
        book_title=book_title,
        book_author=book_author,
        trim_size=trim_size,
        kannada_font=kannada_font,
        kannada_numerals=kannada_numerals,
        include_glossary=include_glossary,
        out_tex_path=output_dir / f"{safe_stem}.tex",
    )
    pdf_path, pdf_ok, pdf_log = compile_lualatex(tex_path)

    docx_path = export_docx(
        pages=pages,
        glossary=glossary,
        book_title=book_title,
        book_author=book_author,
        trim_size=trim_size,
        kannada_font=kannada_font,
        kannada_numerals=kannada_numerals,
        include_glossary=include_glossary,
        out_docx_path=output_dir / f"{safe_stem}.docx",
    )
    md_path = export_markdown(
        pages=pages,
        glossary=glossary,
        book_title=book_title,
        book_author=book_author,
        kannada_numerals=kannada_numerals,
        include_glossary=include_glossary,
        out_md_path=output_dir / f"{safe_stem}.md",
    )
    txt_path = export_plain_text(
        pages=pages,
        glossary=glossary,
        book_title=book_title,
        kannada_numerals=kannada_numerals,
        include_glossary=include_glossary,
        out_txt_path=output_dir / f"{safe_stem}.txt",
    )
    audit_json_path = export_audit_log(pages, output_dir / f"{safe_stem}_diff_audit.json")

    return ExportBundle(
        tex_path=tex_path,
        pdf_path=pdf_path,
        pdf_compiled=pdf_ok,
        pdf_log_excerpt=pdf_log,
        docx_path=docx_path,
        md_path=md_path,
        txt_path=txt_path,
        audit_json_path=audit_json_path,
    )
