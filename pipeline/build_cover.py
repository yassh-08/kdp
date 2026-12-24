"""Build an exact-dimension KDP paperback full-wrap cover PDF (with optional CMYK PDF/X-1a export)."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional

import pikepdf
from PIL import Image
from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

try:
    from pipeline.kdp_specs import (
        BARCODE_HEIGHT_IN,
        BARCODE_INSET_IN,
        BARCODE_WIDTH_IN,
        BLEED_IN,
        PT_PER_IN,
        SPINE_CLEARANCE_EACH_SIDE_IN,
        cover_dimensions_in,
        find_system_ttf,
    )
except ImportError:
    from kdp_specs import (
        BARCODE_HEIGHT_IN,
        BARCODE_INSET_IN,
        BARCODE_WIDTH_IN,
        BLEED_IN,
        PT_PER_IN,
        SPINE_CLEARANCE_EACH_SIDE_IN,
        cover_dimensions_in,
        find_system_ttf,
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


def _prepare_rgb_image_bytes(path: Path) -> Image.Image:
    with Image.open(path) as im:
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            bg = Image.new("RGB", im.size, (255, 255, 255))
            rgba = im.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[3])
            return bg
        return im.convert("RGB")


def _export_cmyk_pdfx_ghostscript(src_pdf: Path, dst_pdf: Path) -> bool:
    gs = shutil.which("gswin64c") or shutil.which("gswin32c") or shutil.which("gs")
    if not gs:
        return False
    cmd = [
        gs,
        "-dSAFER",
        "-dBATCH",
        "-dNOPAUSE",
        "-sDEVICE=pdfwrite",
        "-dPDFSETTINGS=/prepress",
        "-dCompatibilityLevel=1.4",
        "-sColorConversionStrategy=CMYK",
        "-dProcessColorModel=/DeviceCMYK",
        "-dEmbedAllFonts=true",
        "-dSubsetFonts=true",
        "-dAutoRotatePages=/None",
        f"-sOutputFile={dst_pdf}",
        str(src_pdf),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Ghostscript CMYK export failed:\n{res.stderr}\n{res.stdout}")
    return True


def build_cover_pdf(
    trim: str,
    pages: int,
    front_image: Path,
    samples: List[Path],
    title: str,
    subtitle: str,
    author: str,
    output_pdf: Path,
    bg_color: str = "#F4F8FB",
    accent_color: str = "#1E4E68",
    paper: str = "white",
    spine_text: bool = False,
    pdfx_cmyk: bool = False,
) -> dict:
    geo = cover_dimensions_in(trim=trim, page_count=pages, paper=paper)
    w_pt = geo.total_w_in * PT_PER_IN
    h_pt = geo.total_h_in * PT_PER_IN
    bleed_pt = BLEED_IN * PT_PER_IN
    tw_pt = geo.trim_w_in * PT_PER_IN
    th_pt = geo.trim_h_in * PT_PER_IN
    spine_pt = geo.spine_w_in * PT_PER_IN

    back_left_trim = bleed_pt
    spine_left = bleed_pt + tw_pt
    front_left_trim = spine_left + spine_pt
    bottom_trim = bleed_pt

    reg_name, reg_path = find_system_ttf(bold=False)
    bold_name, bold_path = find_system_ttf(bold=True)
    if reg_name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(reg_name, str(reg_path)))
    if bold_name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(bold_name, str(bold_path)))

    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    temp_target = output_pdf
    tmp_dir_obj = None
    if pdfx_cmyk:
        tmp_dir_obj = tempfile.TemporaryDirectory()
        temp_target = Path(tmp_dir_obj.name) / "cover_rgb.pdf"

    try:
        c = canvas.Canvas(str(temp_target), pagesize=(w_pt, h_pt), initialFontName=reg_name)
        c.setTitle(f"{title} - Cover")
        c.setAuthor(author)

        # Full-bleed solid background
        c.setFillColor(HexColor(bg_color))
        c.rect(0, 0, w_pt, h_pt, stroke=0, fill=1)

        # --- FRONT COVER ---
        safe_pad = 0.45 * PT_PER_IN
        fc_x = front_left_trim + safe_pad
        fc_w = tw_pt - 2 * safe_pad
        fc_center_x = front_left_trim + tw_pt / 2.0

        # Title header (verbatim match to KDP metadata)
        title_size = 34 if len(title) < 26 else 27
        c.setFillColor(HexColor(accent_color))
        c.setFont(bold_name, title_size)
        ty = bottom_trim + th_pt - 0.85 * PT_PER_IN
        for line in _wrap_text(c, title, bold_name, title_size, fc_w):
            c.drawCentredString(fc_center_x, ty, line)
            ty -= title_size * 1.15

        if subtitle:
            sub_size = 15
            c.setFillColor(black)
            c.setFont(reg_name, sub_size)
            ty -= 6
            for line in _wrap_text(c, subtitle, reg_name, sub_size, fc_w):
                c.drawCentredString(fc_center_x, ty, line)
                ty -= sub_size * 1.25

        # Hero front artwork box framed cleanly above author name
        author_band_top = bottom_trim + 0.95 * PT_PER_IN
        art_top = ty - 0.25 * PT_PER_IN
        art_h = max(1.5 * PT_PER_IN, art_top - author_band_top)
        art_w = fc_w
        art_x = fc_x
        art_y = author_band_top

        c.setFillColor(white)
        c.setStrokeColor(HexColor(accent_color))
        c.setLineWidth(2.0)
        c.roundRect(art_x, art_y, art_w, art_h, radius=14, stroke=1, fill=1)

        hero = _prepare_rgb_image_bytes(front_image)
        iw, ih = hero.size
        pad = 12
        scale = min((art_w - 2 * pad) / iw, (art_h - 2 * pad) / ih)
        draw_w, draw_h = iw * scale, ih * scale
        draw_x = art_x + (art_w - draw_w) / 2.0
        draw_y = art_y + (art_h - draw_h) / 2.0
        c.drawImage(ImageReader(hero), draw_x, draw_y, width=draw_w, height=draw_h)

        # Author name (verbatim match to KDP metadata)
        c.setFillColor(HexColor(accent_color))
        c.setFont(bold_name, 16)
        c.drawCentredString(fc_center_x, bottom_trim + 0.50 * PT_PER_IN, author)

        # --- SPINE (blank by default unless explicitly enabled and permitted) ---
        if spine_text and geo.allow_spine_text:
            usable_pt = spine_pt - 2 * SPINE_CLEARANCE_EACH_SIDE_IN * PT_PER_IN
            spine_font_pt = min(11.0, max(7.0, usable_pt * 0.72))
            c.saveState()
            c.translate(spine_left + spine_pt / 2.0, bottom_trim + th_pt / 2.0)
            c.rotate(-90)
            c.setFillColor(HexColor(accent_color))
            c.setFont(bold_name, spine_font_pt)
            c.drawCentredString(0, -spine_font_pt * 0.35, title)
            c.restoreState()

        # --- BACK COVER ---
        bc_x = back_left_trim + safe_pad
        bc_w = tw_pt - 2 * safe_pad
        bc_center_x = back_left_trim + tw_pt / 2.0

        c.setFillColor(HexColor(accent_color))
        c.setFont(bold_name, 20)
        c.drawCentredString(bc_center_x, bottom_trim + th_pt - 0.75 * PT_PER_IN, "Look Inside!")
        c.setFillColor(black)
        c.setFont(reg_name, 11.5)
        c.drawCentredString(
            bc_center_x,
            bottom_trim + th_pt - 1.05 * PT_PER_IN,
            "Clean, bold single-sided coloring pages designed for relaxed creativity.",
        )

        # Reserved barcode zone: lower-right of back cover, >= 0.25" from bottom trim and spine fold
        barcode_w = BARCODE_WIDTH_IN * PT_PER_IN
        barcode_h = BARCODE_HEIGHT_IN * PT_PER_IN
        barcode_inset = BARCODE_INSET_IN * PT_PER_IN
        barcode_x = spine_left - barcode_inset - barcode_w
        barcode_y = bottom_trim + barcode_inset
        barcode_top = barcode_y + barcode_h

        # Place 4-6 sample thumbnails strictly above the barcode clearance zone
        display_samples = samples[:6]
        if display_samples:
            grid_top = bottom_trim + th_pt - 1.45 * PT_PER_IN
            grid_bottom = barcode_top + 0.45 * PT_PER_IN
            cols = 2 if len(display_samples) <= 4 else 3
            rows = (len(display_samples) + cols - 1) // cols
            gap = 0.25 * PT_PER_IN
            cell_w = (bc_w - (cols - 1) * gap) / cols
            cell_h = (grid_top - grid_bottom - (rows - 1) * gap) / rows

            for idx, sp in enumerate(display_samples):
                r = idx // cols
                col = idx % cols
                sx = bc_x + col * (cell_w + gap)
                sy = grid_top - (r + 1) * cell_h - r * gap
                c.setFillColor(white)
                c.setStrokeColor(HexColor(accent_color))
                c.setLineWidth(1.2)
                c.rect(sx, sy, cell_w, cell_h, stroke=1, fill=1)
                sim = _prepare_rgb_image_bytes(sp)
                siw, sih = sim.size
                spad = 6
                sscale = min((cell_w - 2 * spad) / siw, (cell_h - 2 * spad) / sih)
                dw, dh = siw * sscale, sih * sscale
                c.drawImage(
                    ImageReader(sim),
                    sx + (cell_w - dw) / 2.0,
                    sy + (cell_h - dh) / 2.0,
                    width=dw,
                    height=dh,
                )

        # Solid pure-white clear barcode reserve box (no border printed on final book)
        c.setFillColor(white)
        c.rect(barcode_x, barcode_y, barcode_w, barcode_h, stroke=0, fill=1)

        c.showPage()
        c.save()

        cmyk_converted = False
        if pdfx_cmyk:
            cmyk_converted = _export_cmyk_pdfx_ghostscript(temp_target, output_pdf)
            if not cmyk_converted:
                shutil.copy2(temp_target, output_pdf)
    finally:
        if tmp_dir_obj is not None:
            tmp_dir_obj.cleanup()

    # Verify final MediaBox matches KDP formula within +-0.005 in
    with pikepdf.open(output_pdf) as pdf:
        mb = [float(v) for v in pdf.pages[0].MediaBox]
        actual_w_in = (mb[2] - mb[0]) / PT_PER_IN
        actual_h_in = (mb[3] - mb[1]) / PT_PER_IN
    assert abs(actual_w_in - geo.total_w_in) <= 0.005, (
        f"Cover width mismatch: got {actual_w_in:.4f}, expected {geo.total_w_in:.4f}"
    )
    assert abs(actual_h_in - geo.total_h_in) <= 0.005, (
        f"Cover height mismatch: got {actual_h_in:.4f}, expected {geo.total_h_in:.4f}"
    )

    return {
        "output_pdf": str(output_pdf),
        "trim": trim,
        "pages": pages,
        "paper": paper,
        "spine_w_in": round(geo.spine_w_in, 4),
        "expected_size_in": [round(geo.total_w_in, 4), round(geo.total_h_in, 4)],
        "actual_size_in": [round(actual_w_in, 4), round(actual_h_in, 4)],
        "cmyk_converted": cmyk_converted,
        "file_size_mb": round(output_pdf.stat().st_size / (1024 * 1024), 3),
        "spine_note": geo.spine_note,
        "barcode_zone_in": {
            "w": BARCODE_WIDTH_IN,
            "h": BARCODE_HEIGHT_IN,
            "inset_from_bottom_trim_and_spine": BARCODE_INSET_IN,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build exact-dimension KDP paperback cover PDF.")
    parser.add_argument("--trim", default="8.5x11", choices=["8.5x11", "8.5x8.5"])
    parser.add_argument("--pages", required=True, type=int)
    parser.add_argument("--front-image", required=True, type=Path)
    parser.add_argument("--samples", nargs="*", default=[], type=Path)
    parser.add_argument("--title", required=True)
    parser.add_argument("--subtitle", default="")
    parser.add_argument("--author", required=True)
    parser.add_argument("--bg-color", default="#F4F8FB")
    parser.add_argument("--accent-color", default="#1E4E68")
    parser.add_argument("--paper", default="white", choices=["white", "cream", "groundwood"])
    parser.add_argument("--spine-text", action="store_true")
    parser.add_argument("--pdfx", action="store_true", help="Convert cover to CMYK via Ghostscript")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    result = build_cover_pdf(
        trim=args.trim,
        pages=args.pages,
        front_image=args.front_image,
        samples=args.samples,
        title=args.title,
        subtitle=args.subtitle,
        author=args.author,
        output_pdf=args.output,
        bg_color=args.bg_color,
        accent_color=args.accent_color,
        paper=args.paper,
        spine_text=args.spine_text,
        pdfx_cmyk=args.pdfx,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
