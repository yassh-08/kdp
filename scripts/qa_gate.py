"""Blocking local $0 QA gate for both KDP tracks (coloring_book & childrens_storybook).

ALWAYS writes 03_final_export/qa_report.json with "human_approved": null (never auto-approves!)
and exports preview PNG thumbnails to 03_final_export/qa_previews/.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

import numpy as np
import pikepdf
import pypdfium2 as pdfium

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.kdp_specs import BLEED_IN, PT_PER_IN, get_trim_in  # noqa: E402
from pipeline.qa_audit import _check_pdf_structure, _walk_fonts_in_resources, audit_pdf  # noqa: E402

BOOKS_ROOT = REPO_ROOT / "01_BOOKS"


def _export_previews(pdf_path: Path, previews_dir: Path, max_pages: int = 8) -> List[str]:
    previews_dir.mkdir(parents=True, exist_ok=True)
    saved: List[str] = []
    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        n = len(doc)
        indices = sorted(set(list(range(min(n, max_pages - 1))) + [n - 1])) if n > 0 else []
        for idx in indices:
            bm = doc[idx].render(scale=1.2).to_pil().convert("RGB")
            out_p = previews_dir / f"page_{idx + 1:03d}.png"
            bm.save(out_p, format="PNG")
            saved.append(str(out_p))
    finally:
        doc.close()
    return saved


def _audit_storybook(
    pdf_path: Path,
    book_dir: Path,
    spec: dict,
    out_dir: Path,
    smoke_test: bool = False,
) -> dict:
    trim = spec.get("trim", "8.5x8.5")
    bleed = bool(spec.get("bleed", True))
    tw_in, th_in = get_trim_in(trim)
    exp_w = tw_in + (BLEED_IN if bleed else 0.0)
    exp_h = th_in + (2 * BLEED_IN if bleed else 0.0)

    violations: List[str] = []
    non_pagecount_violations: List[str] = []

    def add_v(msg: str, is_pc: bool = False) -> None:
        violations.append(msg)
        if not is_pc:
            non_pagecount_violations.append(msg)

    struct_ok, struct_msg = _check_pdf_structure(pdf_path)
    if not struct_ok:
        add_v(f"PDF structural check failed: {struct_msg}")

    unembedded: List[str] = []
    seen: set = set()
    low_dpi_pages: List[str] = []
    blank_pages: List[int] = []

    with pikepdf.open(pdf_path) as pdf:
        page_count = len(pdf.pages)
        if page_count < 24:
            add_v(f"page_count: storybook below KDP minimum 24 pages (got {page_count})", is_pc=True)

        pdoc = pdfium.PdfDocument(str(pdf_path))
        try:
            for idx, page in enumerate(pdf.pages):
                pnum = idx + 1
                mb = [float(v) for v in page.MediaBox]
                pw_in = (mb[2] - mb[0]) / PT_PER_IN
                ph_in = (mb[3] - mb[1]) / PT_PER_IN
                if abs(pw_in - exp_w) > 0.008 or abs(ph_in - exp_h) > 0.008:
                    add_v(f"p{pnum}: MediaBox {pw_in:.3f}x{ph_in:.3f} != {exp_w:.3f}x{exp_h:.3f} in")

                _walk_fonts_in_resources(page.get("/Resources"), seen, unembedded, pnum)

                # Image DPI check
                res = page.get("/Resources")
                xobjs = res.get("/XObject") if isinstance(res, pikepdf.Dictionary) else None
                if isinstance(xobjs, pikepdf.Dictionary):
                    for _, xo in xobjs.items():
                        if str(xo.get("/Subtype", "")) == "/Image":
                            pim = pikepdf.PdfImage(xo)
                            iw, ih = pim.as_pil_image().size
                            eff_dpi = min(iw / max(0.01, pw_in), ih / max(0.01, ph_in))
                            if eff_dpi < 300.0:
                                msg = f"p{pnum}: effective_dpi {eff_dpi:.1f} < 300"
                                low_dpi_pages.append(msg)
                                add_v(msg)

                # Unintentionally blank page check
                arr = np.array(pdoc[idx].render(scale=0.5).to_pil().convert("L"), dtype=np.uint8)
                if float(np.std(arr)) < 0.5:
                    blank_pages.append(pnum)
                    add_v(f"p{pnum}: unintentionally blank storybook page")
        finally:
            pdoc.close()

    for uf in unembedded:
        add_v(f"unembedded_font: {uf}")

    # Check story_text.json safe-margin bounds (>= 0.5" gutter, >= 0.375" outer)
    story_path = book_dir / "00_prompts" / "story_text.json"
    if story_path.exists():
        entries = json.loads(story_path.read_text(encoding="utf-8"))
        for e in entries:
            pnum = int(e.get("page", 1))
            is_recto = (pnum % 2) == 1
            min_left = 0.5 if is_recto else 0.375
            min_right = 0.375 if is_recto else 0.5
            if "left_in" in e and float(e["left_in"]) < min_left:
                add_v(f"p{pnum}: story text margin_violation left_in={e['left_in']} < {min_left}")
            if "right_in" in e and float(e["right_in"]) < min_right:
                add_v(f"p{pnum}: story text margin_violation right_in={e['right_in']} < {min_right}")
            if "top_in" in e and float(e["top_in"]) < 0.375:
                add_v(f"p{pnum}: story text margin_violation top_in={e['top_in']} < 0.375")
            if "bottom_in" in e and float(e["bottom_in"]) < 0.375:
                add_v(f"p{pnum}: story text margin_violation bottom_in={e['bottom_in']} < 0.375")

    # Check no spine text allowed if page_count < 79 (inspect cover.pdf if present)
    cover_pdf = out_dir / "cover.pdf"
    if page_count < 79 and cover_pdf.exists():
        with pikepdf.open(cover_pdf) as cpdf:
            # Verify cover width matches formula
            cb = [float(v) for v in cpdf.pages[0].MediaBox]
            cw_in = (cb[2] - cb[0]) / PT_PER_IN
            paper = spec.get("paper", "premium_color")
            mult = 0.002347 if paper == "premium_color" else 0.002252
            exp_cov_w = 0.125 + tw_in + page_count * mult + tw_in + 0.125
            if abs(cw_in - exp_cov_w) > 0.01:
                add_v(f"cover_width_mismatch: {cw_in:.4f} != {exp_cov_w:.4f}")

    overall_pass = len(violations) == 0
    smoke_ok = smoke_test and (len(non_pagecount_violations) == 0)
    previews = _export_previews(pdf_path, out_dir / "qa_previews")

    report = {
        "book": book_dir.name,
        "track": "childrens_storybook",
        "pdf": str(pdf_path),
        "page_count": page_count,
        "structural_ok": struct_ok,
        "unembedded_fonts": unembedded,
        "blank_pages": blank_pages,
        "low_dpi_pages": low_dpi_pages,
        "overall_pass": overall_pass,
        "smoke_test_ok": smoke_ok,
        "human_approved": None,  # NEVER auto-approve!
        "violations": violations,
        "previews": previews,
    }
    return report


def run_qa_gate(
    book_slug: str,
    track: str,
    smoke_test: bool = False,
    books_root: Path = BOOKS_ROOT,
) -> dict:
    book_dir = books_root / book_slug
    out_dir = book_dir / "03_final_export"
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = out_dir / "interior.pdf"
    spec = json.loads((book_dir / "00_prompts" / "book_spec.json").read_text(encoding="utf-8"))

    if track == "coloring_book":
        report = audit_pdf(
            pdf_path=pdf_path,
            trim=spec.get("trim", "8.5x8.5"),
            out_dir=out_dir,
            smoke_test=smoke_test,
        )
        report["book"] = book_slug
        report["track"] = "coloring_book"
        report["human_approved"] = None  # NEVER auto-approve!
        report["previews"] = _export_previews(pdf_path, out_dir / "qa_previews")
    else:
        report = _audit_storybook(pdf_path, book_dir, spec, out_dir, smoke_test=smoke_test)

    (out_dir / "qa_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Blocking local $0 QA gate for both KDP tracks.")
    parser.add_argument("--book", required=True)
    parser.add_argument("--track", required=True, choices=["coloring_book", "childrens_storybook"])
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()

    rep = run_qa_gate(args.book, args.track, smoke_test=args.smoke_test)
    status = "QA PASS (awaiting human_approved: true)" if rep["overall_pass"] else (
        "SMOKE TEST OK (page_count only)" if rep.get("smoke_test_ok") else "QA FAIL"
    )
    print(f"=== {status} ===")
    print(json.dumps({k: v for k, v in rep.items() if k != "pages"}, indent=2))
    sys.exit(0 if (rep["overall_pass"] or rep.get("smoke_test_ok")) else 1)


if __name__ == "__main__":
    main()
