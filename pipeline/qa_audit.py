"""Zero-AGPL automated KDP print QA preflight auditor (pikepdf + pypdfium2 + ImageHash).

Checks:
1. PDF structural integrity (pikepdf --check)
2. Page count parity & range (even, 24..108 for flat US/AU large-trim cost)
3. Consecutive blank pages (<= 4 front/middle, <= 10 end)
4. Page geometry / MediaBox within +-0.007 in of trim
5. Embedded fonts (zero unembedded fonts like default Helvetica)
6. Effective image DPI (>= 300) and raw stray gray pixels (== 0.0% for 1-bit art)
7. KDP margin danger-zone scan (0 dark pixels inside gutter 0.375" / outside 0.25")
8. Minimum stroke width (5th percentile >= 0.75 pt via skeleton + distanceTransform)
9. Near-duplicate detection (256-bit perceptual hash Hamming distance > min_phash_dist)
"""

from __future__ import annotations

import argparse
import base64
import html
import io
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import imagehash
import numpy as np
import pikepdf
import pypdfium2 as pdfium
from PIL import Image
from skimage.morphology import skeletonize

try:
    from pipeline.kdp_specs import (
        MIN_LINE_WIDTH_PT,
        MIN_OUTSIDE_NO_BLEED_IN,
        PT_PER_IN,
        get_trim_in,
        min_gutter_in,
    )
except ImportError:
    from kdp_specs import (
        MIN_LINE_WIDTH_PT,
        MIN_OUTSIDE_NO_BLEED_IN,
        PT_PER_IN,
        get_trim_in,
        min_gutter_in,
    )

Image.MAX_IMAGE_PIXELS = None


def _check_pdf_structure(pdf_path: Path) -> Tuple[bool, str]:
    """Run pikepdf structural check without AGPL dependencies."""
    try:
        job = pikepdf.Job(["pikepdf", "--check", str(pdf_path)])
        job.run()
        return True, "OK"
    except Exception as exc:
        return False, str(exc)


def _walk_fonts_in_resources(resources: Any, seen: set, unembedded: List[str], page_num: int) -> None:
    if resources is None or not isinstance(resources, pikepdf.Dictionary):
        return
    fonts = resources.get("/Font")
    if isinstance(fonts, pikepdf.Dictionary):
        for name, font_obj in fonts.items():
            try:
                objgen = font_obj.objgen
                if objgen != (0, 0) and objgen in seen:
                    continue
                if objgen != (0, 0):
                    seen.add(objgen)
            except Exception:
                pass
            subtype = str(font_obj.get("/Subtype", ""))
            base_font = str(font_obj.get("/BaseFont", name))
            if subtype == "/Type3":
                continue
            # Type0 fonts store FontDescriptor inside DescendantFonts[0]
            descriptor = font_obj.get("/FontDescriptor")
            if subtype == "/Type0" and "/DescendantFonts" in font_obj:
                desc_list = font_obj["/DescendantFonts"]
                if len(desc_list) > 0:
                    descriptor = desc_list[0].get("/FontDescriptor")
            embedded = False
            if descriptor is not None:
                for key in ("/FontFile", "/FontFile2", "/FontFile3"):
                    if key in descriptor:
                        embedded = True
                        break
            if not embedded:
                unembedded.append(f"p{page_num}:{base_font} ({subtype})")

    xobjects = resources.get("/XObject")
    if isinstance(xobjects, pikepdf.Dictionary):
        for _, xobj in xobjects.items():
            try:
                if str(xobj.get("/Subtype", "")) == "/Form" and "/Resources" in xobj:
                    _walk_fonts_in_resources(xobj["/Resources"], seen, unembedded, page_num)
            except Exception:
                pass


def _measure_stroke_width_pt(gray_arr: np.ndarray, dpi: float) -> Tuple[float, float]:
    """Return (5th_percentile_stroke_pt, median_stroke_pt) using skeleton + distanceTransform."""
    fg = (gray_arr < 128).astype(np.uint8)
    if int(fg.sum()) < 50:
        return 0.0, 0.0
    dist = cv2.distanceTransform(fg, cv2.DIST_L2, 5)
    skel = skeletonize(fg > 0)
    widths_px = 2.0 * dist[skel]
    if widths_px.size == 0:
        return 0.0, 0.0
    # Drop extreme single-pixel endpoint artifacts softly via 5th percentile
    p5_pt = float(np.percentile(widths_px, 5) * PT_PER_IN / dpi)
    p50_pt = float(np.percentile(widths_px, 50) * PT_PER_IN / dpi)
    return round(p5_pt, 3), round(p50_pt, 3)


def _check_margins_dark_pixels(
    gray_arr: np.ndarray,
    dpi_x: float,
    dpi_y: float,
    page_num_1based: int,
    gutter_in: float,
    outside_in: float,
) -> int:
    """Count dark pixels (< 128) inside KDP's mandatory blank margin danger zones.

    Odd pages are right-hand (recto): gutter is on the LEFT edge.
    Even pages are left-hand (verso): gutter is on the RIGHT edge.
    """
    h, w = gray_arr.shape
    is_recto = (page_num_1based % 2) == 1
    left_in = gutter_in if is_recto else outside_in
    right_in = outside_in if is_recto else gutter_in
    top_in = outside_in
    bottom_in = outside_in

    left_px = max(0, int(round(left_in * dpi_x)))
    right_px = max(0, int(round(right_in * dpi_x)))
    top_px = max(0, int(round(top_in * dpi_y)))
    bottom_px = max(0, int(round(bottom_in * dpi_y)))

    dark = gray_arr < 128
    # Build danger-zone mask strictly outside safe rectangle
    danger = np.ones((h, w), dtype=bool)
    danger[top_px : max(top_px, h - bottom_px), left_px : max(left_px, w - right_px)] = False
    return int(np.sum(dark & danger))


def _render_thumbnail_b64(doc: pdfium.PdfDocument, page_idx: int, max_width: int = 240) -> str:
    page = doc[page_idx]
    w_pt, h_pt = page.get_size()
    scale = max_width / max(1.0, w_pt)
    bitmap = page.render(scale=scale)
    pil_img = bitmap.to_pil().convert("RGB")
    buf = io.BytesIO()
    pil_img.save(buf, format="PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _extract_fullpage_image_gray(page: pikepdf.Page) -> Optional[Tuple[np.ndarray, float, float]]:
    """Extract the largest raster XObject image on the page and its effective (dpi_x, dpi_y)."""
    resources = page.get("/Resources")
    if not isinstance(resources, pikepdf.Dictionary):
        return None
    xobjects = resources.get("/XObject")
    if not isinstance(xobjects, pikepdf.Dictionary):
        return None

    mb = [float(v) for v in page.MediaBox]
    page_w_in = (mb[2] - mb[0]) / PT_PER_IN
    page_h_in = (mb[3] - mb[1]) / PT_PER_IN

    best: Optional[Tuple[int, np.ndarray, float, float]] = None
    for _, xobj in xobjects.items():
        if str(xobj.get("/Subtype", "")) != "/Image":
            continue
        pimg = pikepdf.PdfImage(xobj)
        pil_im = pimg.as_pil_image()
        gray = np.array(pil_im.convert("L"), dtype=np.uint8)
        iw, ih = pil_im.size
        dpi_x = iw / max(0.01, page_w_in)
        dpi_y = ih / max(0.01, page_h_in)
        area = iw * ih
        if best is None or area > best[0]:
            best = (area, gray, dpi_x, dpi_y)
    if best is None:
        return None
    return best[1], best[2], best[3]


def _write_contact_sheet(out_path: Path, report: dict, thumbs: List[str]) -> None:
    overall_cls = "pass" if report["overall_pass"] else "fail"
    overall_label = "QA PASS" if report["overall_pass"] else (
        "SMOKE TEST OK (only page_count failed)" if report.get("smoke_test_ok") else "QA FAIL"
    )
    cards = []
    for p, b64 in zip(report["pages"], thumbs):
        status_cls = "pass" if p["page_pass"] else "fail"
        badge = "PASS" if p["page_pass"] else "FAIL"
        kind = p["kind"]
        metrics = [f"Type: {kind}"]
        if p.get("effective_dpi") is not None:
            metrics.append(f"DPI: {p['effective_dpi']:.0f}")
        if p.get("gray_pct") is not None:
            metrics.append(f"Gray: {p['gray_pct']:.2f}%")
        if p.get("min_line_pt") is not None:
            metrics.append(f"Line p5: {p['min_line_pt']:.2f} pt")
        if p.get("ink_pct") is not None:
            metrics.append(f"Ink: {p['ink_pct']:.1f}%")
        if p.get("margin_dark_px"):
            metrics.append(f"Margin px: {p['margin_dark_px']}")
        issues_html = ""
        if p["issues"]:
            issues_html = "<div class='issues'>" + html.escape(" | ".join(p["issues"])) + "</div>"
        cards.append(
            f"<div class='card {status_cls}'>"
            f"<div class='hdr'><span>Page {p['page']}</span><span class='badge {status_cls}'>{badge}</span></div>"
            f"<img src='data:image/png;base64,{b64}' alt='Page {p['page']}'/>"
            f"<div class='meta'>{' · '.join(html.escape(m) for m in metrics)}</div>"
            f"{issues_html}</div>"
        )

    violations_html = ""
    if report["violations"]:
        li = "".join(f"<li>{html.escape(v)}</li>" for v in report["violations"])
        violations_html = f"<div class='box fail'><h3>Violations</h3><ul>{li}</ul></div>"

    doc_html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>KDP QA Contact Sheet</title>
<style>
  body {{ font-family: Segoe UI, Arial, sans-serif; margin: 24px; background: #f6f8fa; color: #1f2328; }}
  .summary {{ padding: 16px 20px; border-radius: 10px; margin-bottom: 20px; background: #fff; border: 2px solid #d0d7de; }}
  .summary.pass {{ border-color: #1a7f37; }}
  .summary.fail {{ border-color: #cf222e; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 16px; }}
  .card {{ background: #fff; border: 1.5px solid #d0d7de; border-radius: 8px; padding: 10px; }}
  .card.fail {{ border-color: #cf222e; background: #fff5f5; }}
  .hdr {{ display: flex; justify-content: space-between; font-weight: 600; margin-bottom: 8px; }}
  .badge {{ font-size: 11px; padding: 2px 7px; border-radius: 10px; color: #fff; }}
  .badge.pass {{ background: #1a7f37; }}
  .badge.fail {{ background: #cf222e; }}
  img {{ width: 100%; height: auto; border: 1px solid #d8dee4; background: #fff; }}
  .meta {{ font-size: 12px; color: #57606a; margin-top: 8px; }}
  .issues {{ font-size: 11px; color: #cf222e; margin-top: 4px; font-weight: 600; }}
  .box.fail {{ background: #fff5f5; border: 1px solid #cf222e; border-radius: 8px; padding: 12px 18px; margin-bottom: 20px; }}
</style>
</head>
<body>
  <div class="summary {overall_cls}">
    <h1 style="margin:0 0 6px 0;">{html.escape(overall_label)}</h1>
    <div><strong>File:</strong> {html.escape(report['pdf'])} &nbsp;|&nbsp;
         <strong>Pages:</strong> {report['page_count']} &nbsp;|&nbsp;
         <strong>Trim:</strong> {html.escape(report['trim'])} &nbsp;|&nbsp;
         <strong>Art pages:</strong> {report['art_page_count']} &nbsp;|&nbsp;
         <strong>Size:</strong> {report['file_size_mb']} MB</div>
  </div>
  {violations_html}
  <div class="grid">{''.join(cards)}</div>
</body>
</html>
"""
    out_path.write_text(doc_html, encoding="utf-8")


def audit_pdf(
    pdf_path: Path,
    trim: str = "8.5x11",
    out_dir: Optional[Path] = None,
    min_dpi: float = 300.0,
    min_line_pt: float = MIN_LINE_WIDTH_PT,
    min_phash_dist: int = 20,
    max_gray_pct: float = 0.0,
    smoke_test: bool = False,
) -> dict:
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    tw_in, th_in = get_trim_in(trim)
    violations: List[str] = []
    warnings: List[str] = []
    non_pagecount_violations: List[str] = []

    def add_violation(msg: str, is_page_count: bool = False) -> None:
        violations.append(msg)
        if not is_page_count:
            non_pagecount_violations.append(msg)

    # 1. PDF Structural Integrity
    struct_ok, struct_msg = _check_pdf_structure(pdf_path)
    if not struct_ok:
        add_violation(f"PDF structural check failed: {struct_msg}")

    page_reports: List[Dict[str, Any]] = []
    art_hashes: List[Tuple[int, imagehash.ImageHash]] = []
    unembedded_fonts: List[str] = []
    seen_fonts: set = set()
    thumbs: List[str] = []

    with pikepdf.open(pdf_path) as pdf:
        page_count = len(pdf.pages)
        # 2. Page count parity & sweet-spot range
        if page_count % 2 != 0:
            add_violation(f"page_count: must be even, got {page_count}", is_page_count=True)
        if page_count < 24:
            add_violation(f"page_count: below KDP minimum 24 pages (got {page_count})", is_page_count=True)
        if page_count > 108:
            add_violation(f"page_count: exceeds 108-page flat-cost cap (got {page_count})", is_page_count=True)

        gutter_req = min_gutter_in(page_count)
        outside_req = MIN_OUTSIDE_NO_BLEED_IN

        pdoc = pdfium.PdfDocument(str(pdf_path))
        try:
            blank_flags: List[bool] = []

            for idx, page in enumerate(pdf.pages):
                pnum = idx + 1
                p_issues: List[str] = []

                # 4. Page Geometry (MediaBox)
                mb = [float(v) for v in page.MediaBox]
                pw_in = (mb[2] - mb[0]) / PT_PER_IN
                ph_in = (mb[3] - mb[1]) / PT_PER_IN
                if abs(pw_in - tw_in) > 0.007 or abs(ph_in - th_in) > 0.007:
                    msg = f"p{pnum}: MediaBox {pw_in:.4f}x{ph_in:.4f} in != {tw_in}x{th_in} in"
                    p_issues.append(msg)
                    add_violation(msg)

                # 5. Embedded Fonts
                before_f = len(unembedded_fonts)
                _walk_fonts_in_resources(page.get("/Resources"), seen_fonts, unembedded_fonts, pnum)
                if len(unembedded_fonts) > before_f:
                    for uf in unembedded_fonts[before_f:]:
                        msg = f"unembedded_font: {uf}"
                        p_issues.append(msg)
                        add_violation(msg)

                # Extract raw image XObject if present (coloring art page)
                img_info = _extract_fullpage_image_gray(page)
                kind = "vector_or_text"
                eff_dpi: Optional[float] = None
                gray_pct: Optional[float] = None
                min_stroke_pt: Optional[float] = None
                med_stroke_pt: Optional[float] = None
                ink_pct: Optional[float] = None
                margin_dark_px = 0
                is_blank = False

                if img_info is not None:
                    kind = "art_image"
                    raw_gray, dpi_x, dpi_y = img_info
                    eff_dpi = min(dpi_x, dpi_y)
                    ink_pct = float(np.mean(raw_gray < 128) * 100.0)
                    gray_pct = float(np.mean((raw_gray > 0) & (raw_gray < 255)) * 100.0)
                    is_blank = ink_pct < 0.01

                    # 6. Effective DPI & stray gray pixels
                    if eff_dpi < min_dpi:
                        msg = f"p{pnum}: effective_dpi {eff_dpi:.1f} < {min_dpi}"
                        p_issues.append(msg)
                        add_violation(msg)
                    if gray_pct > max_gray_pct:
                        msg = f"p{pnum}: stray_gray_pixels {gray_pct:.3f}% > {max_gray_pct}%"
                        p_issues.append(msg)
                        add_violation(msg)

                    # 7. Margin danger-zone scan
                    margin_dark_px = _check_margins_dark_pixels(
                        raw_gray, dpi_x, dpi_y, pnum, gutter_req, outside_req
                    )
                    if margin_dark_px > 0:
                        msg = f"p{pnum}: margin_violation ({margin_dark_px} dark px in safe margin)"
                        p_issues.append(msg)
                        add_violation(msg)

                    # 8. Minimum stroke width
                    if not is_blank:
                        p5, p50 = _measure_stroke_width_pt(raw_gray, eff_dpi)
                        min_stroke_pt = p5
                        med_stroke_pt = p50
                        if p5 < min_line_pt:
                            msg = f"p{pnum}: min_line_width_pt {p5:.3f} < {min_line_pt}"
                            p_issues.append(msg)
                            add_violation(msg)
                        if ink_pct < 1.0:
                            warnings.append(f"p{pnum}: very low ink coverage ({ink_pct:.2f}%)")
                        elif ink_pct > 25.0:
                            warnings.append(f"p{pnum}: very high ink coverage ({ink_pct:.2f}%)")

                        # Perceptual hash for duplicate detection
                        ph = imagehash.phash(Image.fromarray(raw_gray, mode="L"), hash_size=16)
                        art_hashes.append((pnum, ph))
                else:
                    # Render via pypdfium2 at 72 DPI to check blankness of vector/text pages
                    bm = pdoc[idx].render(scale=1.0).to_pil().convert("L")
                    arr = np.array(bm, dtype=np.uint8)
                    ink_pct = float(np.mean(arr < 245) * 100.0)
                    is_blank = ink_pct < 0.01
                    kind = "blank" if is_blank else "vector_or_text"

                blank_flags.append(is_blank)
                if out_dir is not None:
                    thumbs.append(_render_thumbnail_b64(pdoc, idx))

                page_reports.append(
                    {
                        "page": pnum,
                        "kind": kind,
                        "page_pass": len(p_issues) == 0,
                        "effective_dpi": round(eff_dpi, 1) if eff_dpi is not None else None,
                        "gray_pct": round(gray_pct, 4) if gray_pct is not None else None,
                        "min_line_pt": min_stroke_pt,
                        "median_line_pt": med_stroke_pt,
                        "ink_pct": round(ink_pct, 2) if ink_pct is not None else None,
                        "margin_dark_px": margin_dark_px,
                        "issues": p_issues,
                    }
                )
        finally:
            pdoc.close()

        # 3. Consecutive blank pages check (<= 4 front/middle, <= 10 at very end)
        run = 0
        for i, is_b in enumerate(blank_flags):
            if is_b:
                run += 1
            else:
                if run > 4:
                    add_violation(f"blank_pages: {run} consecutive blank pages ending at p{i} (max 4)")
                run = 0
        if run > 10:
            add_violation(f"blank_pages: {run} consecutive trailing blank pages (max 10)")

        # 9. Near-duplicate detection (pairwise 256-bit phash)
        dup_pairs: List[dict] = []
        for i in range(len(art_hashes)):
            for j in range(i + 1, len(art_hashes)):
                p1, h1 = art_hashes[i]
                p2, h2 = art_hashes[j]
                dist = int(h1 - h2)
                if dist <= min_phash_dist:
                    dup_pairs.append({"pages": [p1, p2], "hamming_distance": dist})
                    msg = f"near_duplicate: p{p1} and p{p2} (phash distance {dist} <= {min_phash_dist})"
                    add_violation(msg)
                    page_reports[p1 - 1]["issues"].append(msg)
                    page_reports[p1 - 1]["page_pass"] = False
                    page_reports[p2 - 1]["issues"].append(msg)
                    page_reports[p2 - 1]["page_pass"] = False

    overall_pass = len(violations) == 0
    smoke_test_ok = smoke_test and (len(non_pagecount_violations) == 0)

    report = {
        "pdf": str(pdf_path),
        "trim": trim,
        "page_count": page_count,
        "art_page_count": len(art_hashes),
        "file_size_mb": round(pdf_path.stat().st_size / (1024 * 1024), 3),
        "structural_ok": struct_ok,
        "unembedded_fonts": unembedded_fonts,
        "duplicate_pairs": dup_pairs,
        "overall_pass": overall_pass,
        "smoke_test_ok": smoke_test_ok,
        "violations": violations,
        "warnings": warnings,
        "pages": page_reports,
    }

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "qa_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        _write_contact_sheet(out_dir / "contact_sheet.html", report, thumbs)

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run zero-AGPL KDP QA preflight audit.")
    parser.add_argument("--pdf", required=True, type=Path)
    parser.add_argument("--trim", default="8.5x11", choices=["8.5x11", "8.5x8.5"])
    parser.add_argument("--out-dir", default=None, type=Path)
    parser.add_argument("--min-dpi", default=300.0, type=float)
    parser.add_argument("--min-line-pt", default=MIN_LINE_WIDTH_PT, type=float)
    parser.add_argument("--min-phash-dist", default=20, type=int)
    parser.add_argument("--max-gray-pct", default=0.0, type=float)
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()

    report = audit_pdf(
        pdf_path=args.pdf,
        trim=args.trim,
        out_dir=args.out_dir,
        min_dpi=args.min_dpi,
        min_line_pt=args.min_line_pt,
        min_phash_dist=args.min_phash_dist,
        max_gray_pct=args.max_gray_pct,
        smoke_test=args.smoke_test,
    )
    status = "QA PASS" if report["overall_pass"] else (
        "SMOKE TEST OK (page_count only)" if report["smoke_test_ok"] else "QA FAIL"
    )
    print(f"=== {status} ===")
    print(json.dumps({k: v for k, v in report.items() if k != "pages"}, indent=2))
    if report["overall_pass"] or report["smoke_test_ok"]:
        sys.exit(0)
    sys.exit(1)


if __name__ == "__main__":
    main()
