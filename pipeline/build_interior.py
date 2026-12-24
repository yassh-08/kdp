"""Build a lossless 1-bit KDP interior PDF using img2pdf + pikepdf and embedded-TTF front matter.

NEVER uses ReportLab to place 1-bit coloring pages (ReportLab inflates them to 8-bit RGB).
ReportLab is strictly used for the 4-page text front matter with explicitly embedded TTF fonts.
"""

from __future__ import annotations

import argparse
import io
import json
import tempfile
from pathlib import Path
from typing import List, Optional

import img2pdf
import pikepdf
from PIL import Image
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

try:
    from pipeline.kdp_specs import (
        PT_PER_IN,
        cover_dimensions_in,
        estimate_royalty,
        find_system_ttf,
        get_trim_in,
    )
except ImportError:
    from kdp_specs import (
        PT_PER_IN,
        cover_dimensions_in,
        estimate_royalty,
        find_system_ttf,
        get_trim_in,
    )

Image.MAX_IMAGE_PIXELS = None


def _wrap_text(c: canvas.Canvas, text: str, font_name: str, font_size: float, max_w: float) -> List[str]:
    words = text.split()
    lines: List[str] = []
    cur = ""
    for w in words:
        test = f"{cur} {w}".strip()
        if c.stringWidth(test, font_name, font_size) <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def generate_front_matter_pdf(
    output_path: Path,
    trim: str,
    title: str,
    subtitle: str,
    author: str,
    year: int = 2026,
) -> Path:
    """Create a 4-page front-matter PDF with strictly embedded TTF fonts (zero Helvetica)."""
    tw_in, th_in = get_trim_in(trim)
    w_pt, h_pt = tw_in * PT_PER_IN, th_in * PT_PER_IN

    reg_name, reg_path = find_system_ttf(bold=False)
    bold_name, bold_path = find_system_ttf(bold=True)
    if reg_name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(reg_name, str(reg_path)))
    if bold_name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(bold_name, str(bold_path)))

    # CRITICAL: initialFontName prevents ReportLab from declaring unembedded Helvetica (/F1).
    c = canvas.Canvas(str(output_path), pagesize=(w_pt, h_pt), initialFontName=reg_name)
    c.setTitle(title)
    c.setAuthor(author)
    c.setFillGray(0.0)
    c.setStrokeGray(0.0)

    safe_w = (tw_in - 1.5) * PT_PER_IN

    # Page 1 (Recto): Title Page
    title_size = 34 if len(title) < 28 else 26
    title_lines = _wrap_text(c, title, bold_name, title_size, safe_w)
    y = h_pt * 0.64
    c.setFont(bold_name, title_size)
    for line in title_lines:
        c.drawCentredString(w_pt / 2.0, y, line)
        y -= title_size * 1.25

    if subtitle:
        sub_size = 16
        sub_lines = _wrap_text(c, subtitle, reg_name, sub_size, safe_w)
        y -= 18
        c.setFont(reg_name, sub_size)
        for line in sub_lines:
            c.drawCentredString(w_pt / 2.0, y, line)
            y -= sub_size * 1.35

    c.setFont(bold_name, 14)
    c.drawCentredString(w_pt / 2.0, h_pt * 0.22, author)
    c.showPage()

    # Page 2 (Verso): Copyright & Marker-Blotter Tip
    left_x = 0.9 * PT_PER_IN
    y = h_pt * 0.30
    c.setFont(bold_name, 12)
    c.drawString(left_x, y, "Tip for Coloring With Markers")
    y -= 20
    c.setFont(reg_name, 10.5)
    tip = (
        "Every illustration is printed single-sided on its own right-hand page. "
        "When using alcohol markers or heavy pens, place a blank sheet of cardstock "
        "or thick paper behind the active page to prevent bleed-through."
    )
    for line in _wrap_text(c, tip, reg_name, 10.5, safe_w):
        c.drawString(left_x, y, line)
        y -= 15

    y -= 24
    c.setFont(reg_name, 10)
    c.drawString(left_x, y, f"Copyright (c) {year} {author}")
    y -= 15
    c.drawString(left_x, y, "All rights reserved. Independently published.")
    y -= 15
    c.drawString(left_x, y, "Interior illustrations designed for personal coloring enjoyment.")
    c.showPage()

    # Page 3 (Recto): Color Test Page (pure black >= 1.5 pt outlines, safe margins)
    c.setFont(bold_name, 22)
    c.drawCentredString(w_pt / 2.0, h_pt - 1.2 * PT_PER_IN, "Color Test Page")
    c.setFont(reg_name, 11)
    c.drawCentredString(
        w_pt / 2.0,
        h_pt - 1.55 * PT_PER_IN,
        "Test your pencils, gel pens, and markers here before starting.",
    )

    cols, rows = 3, 4
    margin_x = 0.95 * PT_PER_IN
    grid_top = h_pt - 2.1 * PT_PER_IN
    grid_bottom = 1.0 * PT_PER_IN
    cell_gap = 0.3 * PT_PER_IN
    box_w = (w_pt - 2 * margin_x - (cols - 1) * cell_gap) / cols
    box_h = (grid_top - grid_bottom - (rows - 1) * cell_gap) / rows

    c.setLineWidth(1.5)
    for r in range(rows):
        for col in range(cols):
            bx = margin_x + col * (box_w + cell_gap)
            by = grid_top - (r + 1) * box_h - r * cell_gap
            c.roundRect(bx, by, box_w, box_h, radius=8, stroke=1, fill=0)
    c.showPage()

    # Page 4 (Verso): Intentionally blank so first coloring page opens on odd Recto Page 5
    c.showPage()
    c.save()
    return output_path


def _png_to_lossless_pdf_bytes(png_path: Path, trim_w_in: float, trim_h_in: float) -> bytes:
    """Pack a single 1-bit PNG losslessly into a 1-page PDF sized to exact trim dimensions."""
    layout_fun = img2pdf.get_layout_fun(
        (img2pdf.in_to_pt(trim_w_in), img2pdf.in_to_pt(trim_h_in))
    )
    return img2pdf.convert(str(png_path), layout_fun=layout_fun)


def _blank_page_pdf_size(trim_w_in: float, trim_h_in: float) -> tuple[float, float]:
    return (trim_w_in * PT_PER_IN, trim_h_in * PT_PER_IN)


def build_interior_pdf(
    clean_dir: Path,
    output_pdf: Path,
    trim: str = "8.5x11",
    title: str = "Coloring Book",
    subtitle: str = "Bold & Easy Illustrations",
    author: str = "Author Name",
    front_pdf: Optional[Path] = None,
    year: int = 2026,
) -> dict:
    """Assemble front matter + alternating (1-bit art page, blank verso) into interior.pdf."""
    tw_in, th_in = get_trim_in(trim)
    art_files = sorted(
        p for p in clean_dir.iterdir() if p.is_file() and p.suffix.lower() in {".png", ".tif", ".tiff"}
    )
    if not art_files:
        raise FileNotFoundError(f"No cleaned PNG/TIFF art files found in {clean_dir}")

    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    w_pt, h_pt = _blank_page_pdf_size(tw_in, th_in)

    with tempfile.TemporaryDirectory() as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        if front_pdf is None:
            front_path = tmp_dir / "front.pdf"
            generate_front_matter_pdf(front_path, trim, title, subtitle, author, year=year)
        else:
            front_path = front_pdf

        merged = pikepdf.Pdf.new()

        with pikepdf.open(front_path) as fpdf:
            merged.pages.extend(fpdf.pages)

        # Ensure first art page starts on an odd (right-hand / recto) page
        if len(merged.pages) % 2 != 0:
            merged.add_blank_page(page_size=(w_pt, h_pt))

        for art_path in art_files:
            # Verify source is truly 1-bit before packing
            with Image.open(art_path) as im:
                if im.mode != "1":
                    raise ValueError(
                        f"{art_path.name} is mode='{im.mode}', expected '1' (1-bit pure B&W). "
                        "Run pipeline/clean_lineart.py first."
                    )
            pdf_bytes = _png_to_lossless_pdf_bytes(art_path, tw_in, th_in)
            with pikepdf.open(io.BytesIO(pdf_bytes)) as apdf:
                merged.pages.extend(apdf.pages)
            # Blank white verso backing page
            merged.add_blank_page(page_size=(w_pt, h_pt))

        # Final even-page safety guard
        if len(merged.pages) % 2 != 0:
            merged.add_blank_page(page_size=(w_pt, h_pt))

        merged.save(str(output_pdf))

    page_count = len(pikepdf.open(output_pdf).pages)
    size_mb = output_pdf.stat().st_size / (1024 * 1024)
    cover = cover_dimensions_in(trim, page_count, paper="white")
    royalty = estimate_royalty(9.99, page_count, tax_rate=0.10)

    summary = {
        "output_pdf": str(output_pdf),
        "trim": trim,
        "art_pages": len(art_files),
        "total_pages": page_count,
        "file_size_mb": round(size_mb, 3),
        "spine_width_in": round(cover.spine_w_in, 4),
        "spine_width_mm": round(cover.spine_w_in * 25.4, 2),
        "cover_size_in": [round(cover.total_w_in, 4), round(cover.total_h_in, 4)],
        "cover_size_px_300dpi": [cover.total_w_px_300, cover.total_h_px_300],
        "spine_note": cover.spine_note,
        "royalty_at_9_99_usd": royalty,
    }
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Build lossless 1-bit KDP interior PDF.")
    parser.add_argument("--clean-dir", required=True, type=Path, help="Folder of 1-bit cleaned PNGs")
    parser.add_argument("--output", required=True, type=Path, help="Output interior PDF path")
    parser.add_argument("--trim", default="8.5x11", choices=["8.5x11", "8.5x8.5"])
    parser.add_argument("--title", default="Coloring Book")
    parser.add_argument("--subtitle", default="Bold & Easy Illustrations")
    parser.add_argument("--author", default="Author Name")
    parser.add_argument("--front-pdf", default=None, type=Path, help="Optional pre-made front.pdf")
    parser.add_argument("--year", default=2026, type=int)
    parser.add_argument("--dpi", default=600, type=int, help="Informational expected DPI")
    args = parser.parse_args()

    summary = build_interior_pdf(
        clean_dir=args.clean_dir,
        output_pdf=args.output,
        trim=args.trim,
        title=args.title,
        subtitle=args.subtitle,
        author=args.author,
        front_pdf=args.front_pdf,
        year=args.year,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
