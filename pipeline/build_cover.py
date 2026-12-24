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


def _crop_to_fill_rgb(img: Image.Image, target_w_over_h: float) -> Image.Image:
    """Center-crop RGB image to match target aspect ratio without stretching."""
    iw, ih = img.size
    src_ratio = iw / max(1, ih)
    if abs(src_ratio - target_w_over_h) < 0.005:
        return img
    if src_ratio > target_w_over_h:
        new_w = int(round(ih * target_w_over_h))
        x0 = max(0, (iw - new_w) // 2)
        return img.crop((x0, 0, x0 + new_w, ih))
    new_h = int(round(iw / target_w_over_h))
    y0 = max(0, (ih - new_h) // 2)
    return img.crop((0, y0, iw, y0 + new_h))


SHARED_FONTS_DIR = Path(__file__).resolve().parent.parent / "00_SHARED_ASSETS" / "fonts"


def _find_bubbly_fonts() -> tuple[tuple[str, Path], tuple[str, Path], tuple[str, Path]]:
    """Return ((title_name, path), (sub_name, path), (author_name, path)) preferring commercial-safe OFL/Apache fonts."""
    title_cands = [
        ("SnigletExtraBold", SHARED_FONTS_DIR / "Sniglet-ExtraBold.ttf"),
        ("ChewyRegular", SHARED_FONTS_DIR / "Chewy-Regular.ttf"),
    ]
    sub_cands = [
        ("SnigletRegular", SHARED_FONTS_DIR / "Sniglet-Regular.ttf"),
        ("SnigletExtraBold", SHARED_FONTS_DIR / "Sniglet-ExtraBold.ttf"),
    ]
    auth_cands = [
        ("PacificoRegular", SHARED_FONTS_DIR / "Pacifico-Regular.ttf"),
    ]

    def _pick(cands, bold_fallback):
        for n, p in cands:
            if p.exists():
                return (n, p)
        return find_system_ttf(bold=bold_fallback)

    return _pick(title_cands, True), _pick(sub_cands, False), _pick(auth_cands, False)


def _draw_outlined_centered_text(
    c: canvas.Canvas,
    cx: float,
    y: float,
    text: str,
    font_name: str,
    font_size: float,
    fill_hex: str,
    stroke_hex: str,
    stroke_width: float,
) -> None:
    """Draw chunky bubbly text with thick round-join outline stroke (zero spiky miter artifacts)."""
    tw = c.stringWidth(text, font_name, font_size)
    x = cx - tw / 2.0
    c.saveState()
    c.setLineJoin(1)  # round joins for bubbly smooth outlines
    c.setLineCap(1)
    c.setLineWidth(stroke_width)
    c.setStrokeColor(HexColor(stroke_hex))
    to = c.beginText(x, y)
    to.setFont(font_name, font_size)
    to.setTextRenderMode(1)  # pass 1: pure outer stroke only
    to.textOut(text)
    c.drawText(to)
    c.restoreState()

    c.saveState()
    c.setFillColor(HexColor(fill_hex))
    to_fill = c.beginText(x, y)
    to_fill.setFont(font_name, font_size)
    to_fill.setTextRenderMode(0)  # pass 2: pure crisp inner fill on top
    to_fill.textOut(text)
    c.drawText(to_fill)
    c.restoreState()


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
    full_bleed_front: bool = False,
    cover_style: str = "classic",
    color_samples: Optional[List[Path]] = None,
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

        hero_raw = _prepare_rgb_image_bytes(front_image)

        if cover_style == "bubbly":
            # Register SIL OFL / Apache bubbly & script fonts (no rigid white rectangle!)
            (t_name, t_path), (s_name, s_path), (a_name, a_path) = _find_bubbly_fonts()
            for fn, fp in ((t_name, t_path), (s_name, s_path), (a_name, a_path)):
                if fn not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont(fn, str(fp)))

            panel_x = front_left_trim
            panel_w = w_pt - front_left_trim
            panel_h = h_pt
            cropped = _crop_to_fill_rgb(hero_raw, panel_w / panel_h)
            c.drawImage(ImageReader(cropped), panel_x, 0, width=panel_w, height=panel_h)

            # Warm subtle sparkle dots floating around title area
            c.saveState()
            c.setFillColor(HexColor("#FFF6D6"))
            for dx, dy, r in [(-185, 22, 4.5), (-145, -18, 3.0), (188, 16, 4.5), (154, -22, 3.2), (0, 56, 3.5)]:
                sx = fc_center_x + dx
                sy = bottom_trim + th_pt - 1.15 * PT_PER_IN + dy
                c.circle(sx, sy, r, stroke=0, fill=1)
            c.restoreState()

            # Handwritten script pen name above main title (Cozy market best-practice)
            if author:
                _draw_outlined_centered_text(
                    c, fc_center_x, bottom_trim + th_pt - 0.68 * PT_PER_IN,
                    author, a_name, 20, "#2C1B18", "#FFFFFF", 3.5
                )

            # Chunky ALL-CAPS bubbly title with thick warm dark-brown outline directly on art
            up_title = title.upper()
            title_size = 52 if len(up_title) <= 18 else (44 if len(up_title) <= 26 else 36)
            title_lines = _wrap_text(c, up_title, t_name, title_size, fc_w - 10)
            ty = bottom_trim + th_pt - 1.32 * PT_PER_IN
            for line in title_lines:
                _draw_outlined_centered_text(
                    c, fc_center_x, ty, line, t_name, title_size, "#FFFFFF", "#2C1B18", 10.0
                )
                ty -= title_size * 1.08

            if subtitle:
                sub_size = 13.5
                sub_lines = _wrap_text(c, subtitle, s_name, sub_size, fc_w - 18)
                ty += 2
                for line in sub_lines:
                    _draw_outlined_centered_text(
                        c, fc_center_x, ty, line, s_name, sub_size, "#2C1B18", "#FFFFFF", 3.0
                    )
                    ty -= sub_size * 1.28

        elif full_bleed_front:
            # Draw colorful hero art edge-to-edge covering front cover + top/bottom/right bleed
            panel_x = front_left_trim
            panel_w = w_pt - front_left_trim
            panel_h = h_pt
            cropped = _crop_to_fill_rgb(hero_raw, panel_w / panel_h)
            c.drawImage(ImageReader(cropped), panel_x, 0, width=panel_w, height=panel_h)

            # High-contrast title card floating cleanly over the calm upper ocean area
            title_size = 40 if len(title) < 22 else 32
            sub_size = 12.5
            title_lines = _wrap_text(c, title, bold_name, title_size, fc_w - 32)
            sub_lines = _wrap_text(c, subtitle, reg_name, sub_size, fc_w - 40) if subtitle else []

            card_pad_x = 20
            card_pad_y = 18
            title_leading = title_size * 1.15
            sub_leading = sub_size * 1.32
            title_block_h = len(title_lines) * title_leading
            sub_gap = 10 if sub_lines else 0
            sub_block_h = (len(sub_lines) * sub_leading) if sub_lines else 0
            card_h = title_block_h + sub_gap + sub_block_h + 2 * card_pad_y
            card_w = fc_w
            card_x = fc_x
            card_y = bottom_trim + th_pt - safe_pad - card_h

            # Subtle drop shadow + crisp white pill
            c.saveState()
            c.setFillColor(HexColor("#062C3D"))
            c.setFillAlpha(0.22)
            c.roundRect(card_x + 3, card_y - 4, card_w, card_h, radius=18, stroke=0, fill=1)
            c.setFillColor(white)
            c.setFillAlpha(0.94)
            c.setStrokeColor(HexColor(accent_color))
            c.setLineWidth(2.2)
            c.roundRect(card_x, card_y, card_w, card_h, radius=18, stroke=1, fill=1)
            c.restoreState()

            c.setFillColor(HexColor(accent_color))
            c.setFont(bold_name, title_size)
            ty = card_y + card_h - card_pad_y - title_size * 0.82
            for line in title_lines:
                c.drawCentredString(fc_center_x, ty, line)
                ty -= title_leading

            if sub_lines:
                c.setFillColor(HexColor("#1B313E"))
                c.setFont(reg_name, sub_size)
                ty = card_y + card_h - card_pad_y - title_block_h - sub_gap - sub_size * 0.72
                for line in sub_lines:
                    c.drawCentredString(fc_center_x, ty, line)
                    ty -= sub_leading

            # Clean author pill at bottom inside safe margin
            author_font_sz = 14
            auth_w = max(2.2 * PT_PER_IN, c.stringWidth(author, bold_name, author_font_sz) + 38)
            auth_h = 30
            auth_x = fc_center_x - auth_w / 2.0
            auth_y = bottom_trim + 0.42 * PT_PER_IN
            c.saveState()
            c.setFillColor(HexColor(accent_color))
            c.roundRect(auth_x, auth_y, auth_w, auth_h, radius=15, stroke=0, fill=1)
            c.restoreState()
            c.setFillColor(white)
            c.setFont(bold_name, author_font_sz)
            c.drawCentredString(fc_center_x, auth_y + 10, author)
        else:
            # Classic framed front cover layout (backwards-compatible default)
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

            iw, ih = hero_raw.size
            pad = 12
            scale = min((art_w - 2 * pad) / iw, (art_h - 2 * pad) / ih)
            draw_w, draw_h = iw * scale, ih * scale
            draw_x = art_x + (art_w - draw_w) / 2.0
            draw_y = art_y + (art_h - draw_h) / 2.0
            c.drawImage(ImageReader(hero_raw), draw_x, draw_y, width=draw_w, height=draw_h)

            c.setFillColor(HexColor(accent_color))
            c.setFont(bold_name, 16)
            c.drawCentredString(fc_center_x, bottom_trim + 0.50 * PT_PER_IN, author)

        # --- SPINE (solid accent color in full-bleed mode; blank text when tight) ---
        if full_bleed_front:
            c.setFillColor(HexColor(accent_color))
            c.rect(spine_left, 0, spine_pt, h_pt, stroke=0, fill=1)

        if spine_text and geo.allow_spine_text:
            usable_pt = spine_pt - 2 * SPINE_CLEARANCE_EACH_SIDE_IN * PT_PER_IN
            spine_font_pt = min(11.0, max(7.0, usable_pt * 0.72))
            c.saveState()
            c.translate(spine_left + spine_pt / 2.0, bottom_trim + th_pt / 2.0)
            c.rotate(-90)
            c.setFillColor(white if full_bleed_front else HexColor(accent_color))
            c.setFont(bold_name, spine_font_pt)
            c.drawCentredString(0, -spine_font_pt * 0.35, title)
            c.restoreState()

        # --- BACK COVER ---
        bc_x = back_left_trim + safe_pad
        bc_w = tw_pt - 2 * safe_pad
        bc_center_x = back_left_trim + tw_pt / 2.0

        if full_bleed_front:
            # Top coordinated ocean accent banner on back cover
            band_h = 1.05 * PT_PER_IN
            c.setFillColor(HexColor(accent_color))
            c.rect(0, h_pt - band_h, spine_left, band_h, stroke=0, fill=1)
            c.setFillColor(white)
            c.setFont(bold_name, 20)
            c.drawCentredString(bc_center_x, bottom_trim + th_pt - 0.50 * PT_PER_IN, "Look Inside!")
            c.setFont(reg_name, 10.5)
            c.drawCentredString(
                bc_center_x,
                bottom_trim + th_pt - 0.76 * PT_PER_IN,
                "50 unique single-sided bold & easy pages on crisp white paper.",
            )
        else:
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

        # Bubbly mixed back-cover layout: 2-3 full-color preview cards (top) + 3 B&W cards (bottom)
        if cover_style == "bubbly" and color_samples:
            c_list = color_samples[:3]
            bw_list = samples[:3]
            top_y = bottom_trim + th_pt - 1.25 * PT_PER_IN
            row_h = (top_y - (barcode_top + 0.35 * PT_PER_IN) - 0.28 * PT_PER_IN) / 2.0
            gap = 0.20 * PT_PER_IN

            for r_idx, row_imgs in enumerate((c_list, bw_list)):
                if not row_imgs:
                    continue
                cols = len(row_imgs)
                cell_w = (bc_w - (cols - 1) * gap) / cols
                sy = top_y - (r_idx + 1) * row_h - r_idx * gap
                for col_idx, sp in enumerate(row_imgs):
                    sx = bc_x + col_idx * (cell_w + gap)
                    c.setFillColor(white)
                    c.setStrokeColor(HexColor(accent_color))
                    c.setLineWidth(1.6)
                    c.roundRect(sx, sy, cell_w, row_h, radius=8, stroke=1, fill=1)
                    sim = _prepare_rgb_image_bytes(sp)
                    siw, sih = sim.size
                    spad = 5
                    sscale = min((cell_w - 2 * spad) / siw, (row_h - 2 * spad) / sih)
                    dw, dh = siw * sscale, sih * sscale
                    c.drawImage(
                        ImageReader(sim),
                        sx + (cell_w - dw) / 2.0,
                        sy + (row_h - dh) / 2.0,
                        width=dw,
                        height=dh,
                    )
            # Short clear label bottom-left opposite barcode
            c.setFillColor(HexColor(accent_color))
            c.setFont(bold_name, 11.5)
            c.drawString(bc_x, barcode_y + barcode_h * 0.62, "Color Inspiration + Crisp B&W Lines")
            c.setFillColor(HexColor("#2C1B18"))
            c.setFont(reg_name, 9.0)
            blurb = "Interior pages are single-sided B&W to help prevent bleed-through."
            ly = barcode_y + barcode_h * 0.36
            for line in _wrap_text(c, blurb, reg_name, 9.0, (barcode_x - 16) - bc_x):
                c.drawString(bc_x, ly, line)
                ly -= 12
        else:
            # Place 4-6 sample thumbnails strictly above the barcode clearance zone
            display_samples = samples[:6]
            if display_samples:
                grid_top = bottom_trim + th_pt - (1.22 if full_bleed_front else 1.45) * PT_PER_IN
                grid_bottom = barcode_top + (0.35 if full_bleed_front else 0.45) * PT_PER_IN
                cols = 2 if len(display_samples) <= 4 else 3
                rows = (len(display_samples) + cols - 1) // cols
                gap = 0.22 * PT_PER_IN
                cell_w = (bc_w - (cols - 1) * gap) / cols
                cell_h = (grid_top - grid_bottom - (rows - 1) * gap) / rows

                for idx, sp in enumerate(display_samples):
                    r = idx // cols
                    col = idx % cols
                    sx = bc_x + col * (cell_w + gap)
                    sy = grid_top - (r + 1) * cell_h - r * gap
                    c.setFillColor(white)
                    c.setStrokeColor(HexColor(accent_color))
                    c.setLineWidth(1.5)
                    c.roundRect(sx, sy, cell_w, cell_h, radius=8, stroke=1, fill=1)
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

            # Free full-color inspiration thumbnail on the lower-left back cover (strictly clear of barcode!)
            if full_bleed_front:
                insp_size = 1.25 * PT_PER_IN
                insp_x = bc_x
                insp_y = bottom_trim + 0.30 * PT_PER_IN
                c.setFillColor(white)
                c.setStrokeColor(HexColor(accent_color))
                c.setLineWidth(1.5)
                c.roundRect(insp_x, insp_y, insp_size, insp_size, radius=8, stroke=1, fill=1)
                mini = _crop_to_fill_rgb(hero_raw, 1.0)
                mpad = 4
                c.drawImage(
                    ImageReader(mini),
                    insp_x + mpad,
                    insp_y + mpad,
                    width=insp_size - 2 * mpad,
                    height=insp_size - 2 * mpad,
                )
                tx = insp_x + insp_size + 12
                max_tx_w = (barcode_x - 16) - tx
                if max_tx_w > 70:
                    c.setFillColor(HexColor(accent_color))
                    c.setFont(bold_name, 11)
                    c.drawString(tx, insp_y + insp_size - 16, "Color Inspiration")
                    c.setFillColor(HexColor("#1B313E"))
                    c.setFont(reg_name, 8.8)
                    blurb = (
                        "Try vibrant teal, coral, sunny yellow, and green palettes. "
                        "Interior pages are single-sided B&W to prevent bleed."
                    )
                    ly = insp_y + insp_size - 32
                    for line in _wrap_text(c, blurb, reg_name, 8.8, max_tx_w):
                        c.drawString(tx, ly, line)
                        ly -= 12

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
    parser.add_argument("--full-bleed-front", action="store_true", help="Fill front cover edge-to-edge with color artwork")
    parser.add_argument("--cover-style", default="classic", choices=["classic", "full_bleed", "bubbly"])
    parser.add_argument("--color-samples", nargs="*", default=[], type=Path)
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
        full_bleed_front=args.full_bleed_front or args.cover_style == "bubbly",
        cover_style=args.cover_style,
        color_samples=args.color_samples,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
