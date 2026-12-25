"""Synthetic end-to-end verification tests for the zero-AGPL KDP Python 3.14 pipeline."""

from __future__ import annotations

import io
from pathlib import Path

import img2pdf
import numpy as np
import pikepdf
from PIL import Image, ImageDraw
from reportlab.pdfgen import canvas

from pipeline.build_cover import build_cover_pdf
from pipeline.build_interior import build_interior_pdf
from pipeline.clean_lineart import clean_single_image
from pipeline.kdp_specs import PT_PER_IN, cover_dimensions_in
from pipeline.qa_audit import audit_pdf


def _draw_distinct_art(seed: int, size=(1200, 1600), line_w=16, grayscale_bg=False) -> Image.Image:
    """Create a clearly distinct synthetic bold-and-easy black-on-white coloring page."""
    bg = 248 if grayscale_bg else 255
    im = Image.new("L", size, bg)
    draw = ImageDraw.Draw(im)
    w, h = size
    cx, cy = w // 2, h // 2
    ink = 0 if not grayscale_bg else 40

    # Unique macro layout per seed so 256-bit phash distances are huge (> 20)
    pattern = seed % 12
    if pattern == 0:
        draw.ellipse([cx - 340, cy - 340, cx + 340, cy + 340], outline=ink, width=line_w)
        draw.ellipse([cx - 120, cy - 120, cx + 120, cy + 120], outline=ink, width=line_w)
    elif pattern == 1:
        draw.rectangle([cx - 340, cy - 260, cx + 340, cy + 260], outline=ink, width=line_w)
        draw.line([cx - 340, cy - 260, cx + 340, cy + 260], fill=ink, width=line_w)
    elif pattern == 2:
        pts = [(cx, cy - 380), (cx + 350, cy + 280), (cx - 350, cy + 280)]
        draw.polygon(pts, outline=ink, width=line_w)
    elif pattern == 3:
        for i in range(4):
            d = 110 + i * 90
            draw.rectangle([cx - d, cy - d, cx + d, cy + d], outline=ink, width=line_w)
    elif pattern == 4:
        for y in range(cy - 340, cy + 360, 130):
            draw.line([cx - 320, y, cx + 320, y], fill=ink, width=line_w)
    elif pattern == 5:
        for x in range(cx - 320, cx + 340, 130):
            draw.line([x, cy - 360, x, cy + 360], fill=ink, width=line_w)
    elif pattern == 6:
        pts = [(cx, cy - 380), (cx + 320, cy), (cx, cy + 380), (cx - 320, cy)]
        draw.polygon(pts, outline=ink, width=line_w)
        draw.line([cx - 320, cy, cx + 320, cy], fill=ink, width=line_w)
    elif pattern == 7:
        for dx, dy in [(-180, -200), (180, -200), (-180, 200), (180, 200)]:
            draw.ellipse([cx + dx - 110, cy + dy - 110, cx + dx + 110, cy + dy + 110], outline=ink, width=line_w)
    elif pattern == 8:
        draw.arc([cx - 320, cy - 320, cx + 320, cy + 320], 0, 270, fill=ink, width=line_w)
        draw.line([cx, cy, cx + 320, cy], fill=ink, width=line_w)
    elif pattern == 9:
        for i in range(4):
            r = 160 + i * 65
            draw.ellipse([cx - r, cy - r + 100, cx + r, cy + r - 100], outline=ink, width=line_w)
    elif pattern == 10:
        draw.line([cx - 320, cy - 320, cx + 320, cy + 320], fill=ink, width=line_w)
        draw.line([cx + 320, cy - 320, cx - 320, cy + 320], fill=ink, width=line_w)
        draw.ellipse([cx - 220, cy - 220, cx + 220, cy + 220], outline=ink, width=line_w)
    else:
        draw.rounded_rectangle([cx - 300, cy - 420, cx + 300, cy + 420], radius=120, outline=ink, width=line_w)
        draw.ellipse([cx - 100, cy - 260, cx + 100, cy - 60], outline=ink, width=line_w)
        draw.ellipse([cx - 100, cy + 60, cx + 100, cy + 260], outline=ink, width=line_w)

    return im


def _make_clean_1bit_page(path: Path, dpi: int = 300, trim_in=(8.5, 11.0), seed: int = 0, line_w: int = 12) -> None:
    w, h = round(trim_in[0] * dpi), round(trim_in[1] * dpi)
    art = _draw_distinct_art(seed, size=(w, h), line_w=line_w, grayscale_bg=False)
    im1 = art.convert("1", dither=Image.Dither.NONE)
    im1.save(path, format="PNG", dpi=(dpi, dpi))


def _single_png_to_pdf_page(png_path: Path, trim_in=(8.5, 11.0)) -> bytes:
    layout = img2pdf.get_layout_fun((img2pdf.in_to_pt(trim_in[0]), img2pdf.in_to_pt(trim_in[1])))
    return img2pdf.convert(str(png_path), layout_fun=layout)


def test_clean_lineart_outputs_pure_1bit_600dpi_and_safe_margins(tmp_path: Path) -> None:
    src = tmp_path / "raw_noisy.png"
    dst = tmp_path / "clean.png"
    im = _draw_distinct_art(0, size=(864, 1152), line_w=12, grayscale_bg=True)
    arr = np.array(im, dtype=np.uint8)
    # Add tiny stray speck near edge
    arr[30, 30] = 20
    arr[30, 31] = 20
    Image.fromarray(arr, mode="L").save(src)

    info = clean_single_image(src, dst, trim="8.5x11", dpi=600, threshold_mode="otsu", vectorize=True)
    assert info["out_px"] == [5100, 6600]
    assert info["gray_pct"] == 0.0
    assert info["ink_pct"] > 0.5, f"Expected visible ink after vectorization, got {info['ink_pct']}%"

    with Image.open(dst) as out_im:
        assert out_im.mode == "1"
        assert out_im.size == (5100, 6600)
        out_arr = np.array(out_im.convert("L"), dtype=np.uint8)
        assert np.mean((out_arr > 0) & (out_arr < 255)) == 0.0
        # 0.5" = 300 px at 600 DPI must be completely white
        assert np.all(out_arr[:290, :] == 255)
        assert np.all(out_arr[-290:, :] == 255)
        assert np.all(out_arr[:, :290] == 255)
        assert np.all(out_arr[:, -290:] == 255)


def test_valid_28_page_book_passes_all_qa_checks(tmp_path: Path) -> None:
    clean_dir = tmp_path / "clean"
    clean_dir.mkdir()
    for i in range(12):
        _make_clean_1bit_page(clean_dir / f"{i+1:03d}.png", dpi=300, seed=i, line_w=14)

    interior = tmp_path / "interior.pdf"
    summary = build_interior_pdf(
        clean_dir=clean_dir,
        output_pdf=interior,
        trim="8.5x11",
        title="Ocean Calm Coloring Book",
        subtitle="Bold and Easy Sea Creatures",
        author="Test Studio",
    )
    assert summary["total_pages"] == 28
    assert summary["art_pages"] == 12

    report = audit_pdf(interior, trim="8.5x11", out_dir=tmp_path / "qa")
    assert report["overall_pass"], f"Expected QA PASS, got violations: {report['violations']}"
    assert report["unembedded_fonts"] == []
    assert (tmp_path / "qa" / "qa_report.json").exists()
    assert (tmp_path / "qa" / "contact_sheet.html").exists()


def test_qa_catches_stray_gray_pixels(tmp_path: Path) -> None:
    png = tmp_path / "gray.png"
    im = _draw_distinct_art(0, size=(2550, 3300), line_w=14, grayscale_bg=True)
    im.save(png, format="PNG", dpi=(300, 300))

    pdf_path = tmp_path / "gray.pdf"
    pdf_path.write_bytes(_single_png_to_pdf_page(png))
    report = audit_pdf(pdf_path, trim="8.5x11", smoke_test=True)
    assert not report["overall_pass"]
    assert any("stray_gray_pixels" in v for v in report["violations"])


def test_qa_catches_thin_lines(tmp_path: Path) -> None:
    png = tmp_path / "thin.png"
    # 1 px at 300 DPI = 0.24 pt (< 0.75 pt minimum)
    _make_clean_1bit_page(png, dpi=300, seed=0, line_w=1)
    pdf_path = tmp_path / "thin.pdf"
    pdf_path.write_bytes(_single_png_to_pdf_page(png))
    report = audit_pdf(pdf_path, trim="8.5x11", smoke_test=True)
    assert not report["overall_pass"]
    assert any("min_line_width_pt" in v for v in report["violations"])


def test_qa_catches_gutter_margin_violation(tmp_path: Path) -> None:
    png = tmp_path / "margin.png"
    im = _draw_distinct_art(0, size=(2550, 3300), line_w=14)
    draw = ImageDraw.Draw(im)
    # Paint dark bar inside left gutter (< 0.375" = 112 px on page 1 recto)
    draw.rectangle([20, 1000, 60, 1200], fill=0)
    im.convert("1", dither=Image.Dither.NONE).save(png, format="PNG", dpi=(300, 300))

    pdf_path = tmp_path / "margin.pdf"
    pdf_path.write_bytes(_single_png_to_pdf_page(png))
    report = audit_pdf(pdf_path, trim="8.5x11", smoke_test=True)
    assert not report["overall_pass"]
    assert any("margin_violation" in v for v in report["violations"])


def test_qa_catches_near_duplicate_pages(tmp_path: Path) -> None:
    png1 = tmp_path / "dup1.png"
    png2 = tmp_path / "dup2.png"
    _make_clean_1bit_page(png1, dpi=300, seed=3, line_w=14)
    _make_clean_1bit_page(png2, dpi=300, seed=3, line_w=14)

    merged = pikepdf.Pdf.new()
    for p in (png1, png2):
        with pikepdf.open(io.BytesIO(_single_png_to_pdf_page(p))) as sub:
            merged.pages.extend(sub.pages)
    pdf_path = tmp_path / "dups.pdf"
    merged.save(pdf_path)

    report = audit_pdf(pdf_path, trim="8.5x11", smoke_test=True)
    assert not report["overall_pass"]
    assert any("near_duplicate" in v for v in report["violations"])


def test_qa_catches_low_effective_dpi(tmp_path: Path) -> None:
    png = tmp_path / "lowdpi.png"
    # 850x1100 placed on 8.5x11" = 100 DPI (< 300 DPI)
    _make_clean_1bit_page(png, dpi=100, seed=0, line_w=6)
    pdf_path = tmp_path / "lowdpi.pdf"
    pdf_path.write_bytes(_single_png_to_pdf_page(png))
    report = audit_pdf(pdf_path, trim="8.5x11", smoke_test=True)
    assert not report["overall_pass"]
    assert any("effective_dpi" in v for v in report["violations"])


def test_qa_catches_page_count_and_unembedded_helvetica(tmp_path: Path) -> None:
    pdf_path = tmp_path / "bad_font.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=(8.5 * PT_PER_IN, 11.0 * PT_PER_IN))
    # Default Helvetica is unembedded in PDF
    c.setFont("Helvetica", 18)
    c.drawString(100, 400, "Unembedded Helvetica test")
    c.showPage()
    c.save()

    report = audit_pdf(pdf_path, trim="8.5x11")
    assert not report["overall_pass"]
    assert any("page_count" in v for v in report["violations"])
    assert any("unembedded_font" in v for v in report["violations"])


def test_build_cover_exact_dimensions_for_104_pages(tmp_path: Path) -> None:
    sample = tmp_path / "sample.png"
    _make_clean_1bit_page(sample, dpi=300, seed=0, line_w=14)

    for trim in ("8.5x11", "8.5x8.5"):
        out_cover = tmp_path / f"cover_{trim}.pdf"
        res = build_cover_pdf(
            trim=trim,
            pages=104,
            front_image=sample,
            samples=[sample] * 4,
            title="Ocean Life Coloring Book",
            subtitle="Bold and Easy Designs",
            author="Test Studio",
            output_pdf=out_cover,
            pdfx_cmyk=False,
        )
        geo = cover_dimensions_in(trim, 104, paper="white")
        assert abs(res["actual_size_in"][0] - geo.total_w_in) <= 0.005
        assert abs(res["actual_size_in"][1] - geo.total_h_in) <= 0.005
        assert res["spine_w_in"] == round(104 * 0.002252, 4)

        # Verify cover fonts are embedded too
        qa = audit_pdf(out_cover, trim=trim)
        assert qa["unembedded_fonts"] == []


def test_clean_lineart_strip_color_removes_tinted_fills_and_keeps_black_ink(tmp_path: Path) -> None:
    src = tmp_path / "tinted.png"
    dst = tmp_path / "stripped.png"
    im = Image.new("RGB", (1024, 1024), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    # Yellow fill inside half a circle + dark amber box + light gray wash box
    draw.pieslice([200, 200, 824, 824], start=0, end=180, fill=(245, 210, 90))
    draw.rectangle([120, 120, 420, 320], fill=(150, 85, 30))
    draw.rectangle([580, 120, 880, 320], fill=(185, 185, 185))
    # Thick neutral black circle outline
    draw.ellipse([200, 200, 824, 824], outline=(0, 0, 0), width=14)
    im.save(src)

    info = clean_single_image(src, dst, trim="8.5x8.5", dpi=300, strip_color=True, vectorize=False)
    assert info["gray_pct"] == 0.0
    assert 0.5 < info["ink_pct"] < 8.0, f"Unexpected ink_pct after strip_color: {info['ink_pct']}%"
