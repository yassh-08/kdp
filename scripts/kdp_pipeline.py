"""Dual-track Amazon KDP pipeline orchestrator (Coloring Books & Children's Storybooks).

Subcommands:
  scaffold        Create locked 01_BOOKS/<SLUG>/ tree + book_spec.json + publish_checklist.json
  calc            Compute exact trim, bleed, spine width, full-wrap cover size, spine-text rule
  export-batch    Export resumable Mode B Drive-Batch batch_manifest.json for Colab A100
  build-interior  Assemble lossless 600 DPI 1-bit coloring PDF OR vector-typeset storybook PDF
  build-cover     Assemble bubbly full-wrap CMYK cover PDF via pipeline/build_cover.py
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import List, Optional

import pikepdf
from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.build_cover import build_cover_pdf  # noqa: E402
from pipeline.build_interior import build_interior_pdf  # noqa: E402
from pipeline.clean_lineart import clean_single_image  # noqa: E402
from pipeline.kdp_specs import (  # noqa: E402
    BLEED_IN,
    PT_PER_IN,
    cover_dimensions_in,
    estimate_royalty,
    find_system_ttf,
    get_trim_in,
)

Image.MAX_IMAGE_PIXELS = None

BOOKS_ROOT = REPO_ROOT / "01_BOOKS"
SHARED_FONTS_DIR = REPO_ROOT / "00_SHARED_ASSETS" / "fonts"
BOOK_SUBDIRS = (
    "00_prompts",
    "01_refs",
    "02_pages_raw",
    "03_final_export",
    "04_api_generated/images",
)


def _find_storybook_font() -> tuple[str, Path]:
    candidates = [
        ("SnigletRegular", SHARED_FONTS_DIR / "Sniglet-Regular.ttf"),
        ("ChewyRegular", SHARED_FONTS_DIR / "Chewy-Regular.ttf"),
    ]
    for name, path in candidates:
        if path.exists():
            return name, path
    return find_system_ttf(bold=False)


def _crop_to_fill_rgb(img: Image.Image, target_ratio: float) -> Image.Image:
    iw, ih = img.size
    src_ratio = iw / max(1, ih)
    if abs(src_ratio - target_ratio) < 0.005:
        return img
    if src_ratio > target_ratio:
        nw = int(round(ih * target_ratio))
        x0 = max(0, (iw - nw) // 2)
        return img.crop((x0, 0, x0 + nw, ih))
    nh = int(round(iw / target_ratio))
    y0 = max(0, (ih - nh) // 2)
    return img.crop((0, y0, iw, y0 + nh))


def _wrap_text(c: canvas.Canvas, text: str, font_name: str, font_size: float, max_w: float) -> List[str]:
    words = text.split()
    lines: List[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if c.stringWidth(cand, font_name, font_size) <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def scaffold_book(
    slug: str,
    track: str,
    trim: str,
    pages: int,
    title: str,
    subtitle: str,
    author: str,
    language: str = "en-US",
    bleed: Optional[bool] = None,
    list_price_usd: float = 9.99,
    books_root: Path = BOOKS_ROOT,
) -> Path:
    book_dir = books_root / slug
    for sub in BOOK_SUBDIRS:
        (book_dir / sub).mkdir(parents=True, exist_ok=True)

    if bleed is None:
        bleed = track == "childrens_storybook"
    paper = "white" if track == "coloring_book" else "premium_color"
    geo = cover_dimensions_in(trim=trim, page_count=pages, paper=paper)

    spec = {
        "slug": slug,
        "track": track,
        "title": title,
        "subtitle": subtitle,
        "author": author,
        "language": language,
        "trim": trim,
        "bleed": bleed,
        "page_count": pages,
        "paper": paper,
        "list_price_usd": list_price_usd,
        "spine_width_in": round(geo.spine_w_in, 4),
        "cover_size_in": [round(geo.total_w_in, 4), round(geo.total_h_in, 4)],
        "allow_spine_text": pages >= 79 and geo.allow_spine_text,
        "ai_generated_images": True,
        "low_content": False,
        "reading_age": "3-8" if track == "childrens_storybook" else "adults-teens-seniors",
    }
    (book_dir / "00_prompts" / "book_spec.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")

    checklist = {
        "book": slug,
        "track": track,
        "ai_disclosure_prepared": False,
        "commercial_licenses_verified": False,
        "ip_trademark_cleared": False,
        "metadata_complete": False,
        "title_subtitle_chars": len(f"{title} {subtitle}".strip()),
        "reading_age_set": track == "childrens_storybook",
        "low_content_unchecked": True,
        "price_meets_60pct_cliff": list_price_usd >= 9.99,
        "list_price_usd": list_price_usd,
        "notes": "Complete manual USPTO/EUIPO search and flip flags to true after human review.",
    }
    (book_dir / "03_final_export" / "publish_checklist.json").write_text(
        json.dumps(checklist, indent=2), encoding="utf-8"
    )
    if track == "childrens_storybook":
        st_path = book_dir / "00_prompts" / "story_text.json"
        if not st_path.exists():
            st_path.write_text(json.dumps([], indent=2), encoding="utf-8")
    return book_dir


def calculate_specs(trim: str, pages: int, paper: str, bleed: bool) -> dict:
    tw, th = get_trim_in(trim)
    page_w = tw + (BLEED_IN if bleed else 0.0)
    page_h = th + (2 * BLEED_IN if bleed else 0.0)
    geo = cover_dimensions_in(trim=trim, page_count=pages, paper=paper)
    royalty = estimate_royalty(9.99, pages, tax_rate=0.10) if paper == "white" else None
    return {
        "trim": trim,
        "pages": pages,
        "paper": paper,
        "bleed": bleed,
        "interior_page_in": [round(page_w, 4), round(page_h, 4)],
        "interior_px_300dpi": [round(page_w * 300), round(page_h * 300)],
        "interior_px_600dpi": [round(page_w * 600), round(page_h * 600)],
        "spine_width_in": round(geo.spine_w_in, 4),
        "spine_width_mm": round(geo.spine_w_in * 25.4, 2),
        "full_wrap_cover_in": [round(geo.total_w_in, 4), round(geo.total_h_in, 4)],
        "full_wrap_cover_px_300dpi": [geo.total_w_px_300, geo.total_h_px_300],
        "spine_text_allowed": pages >= 79 and geo.allow_spine_text,
        "spine_note": geo.spine_note,
        "bw_royalty_at_9_99_usd": royalty,
    }


def export_batch_manifest(
    book_slug: str,
    style_anchor: Optional[str] = None,
    books_root: Path = BOOKS_ROOT,
) -> Path:
    """Parse prompt_pack.md page prompts into a resumable Mode B batch_manifest.json."""
    book_dir = books_root / book_slug
    pack_path = book_dir / "00_prompts" / "prompt_pack.md"
    spec_path = book_dir / "00_prompts" / "book_spec.json"
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    text = pack_path.read_text(encoding="utf-8")

    pattern = re.compile(
        r"###\s+(page_\d+)\b[^\n]*\n+```(?:text)?\n(.*?)```",
        re.DOTALL,
    )
    trim = spec.get("trim", "8.5x8.5")
    width, height = (1024, 1024) if trim == "8.5x8.5" else (896, 1152)
    jobs = []
    for m in pattern.finditer(text):
        page_id = m.group(1)
        prompt = " ".join(m.group(2).strip().split())
        if page_id == "page_01":
            # Phase 2 calibration: 2 seeds for page_01 (kept without ref_images so Drive-Batch skips completed files)
            for seed in (42, 108):
                jobs.append(
                    {
                        "page_id": page_id,
                        "output_filename": f"{page_id}_s{seed}.png",
                        "prompt": prompt,
                        "width": width,
                        "height": height,
                        "steps": 16,
                        "seed": seed,
                        "ref_images": [],
                    }
                )
        else:
            jobs.append(
                {
                    "page_id": page_id,
                    "output_filename": f"{page_id}_s42.png",
                    "prompt": prompt,
                    "width": width,
                    "height": height,
                    "steps": 16,
                    "seed": 42,
                    "ref_images": [style_anchor] if style_anchor else [],
                }
            )

    manifest = {
        "book": book_slug,
        "track": spec.get("track", "coloring_book"),
        "model": "black-forest-labs/flux-3-image-klein",
        "model_revision": "3b767ff9b5261d71645e2ec49d87d298d955238d",
        "total_jobs": len(jobs),
        "jobs": jobs,
    }
    out_path = book_dir / "00_prompts" / "batch_manifest.json"
    out_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return out_path


def build_storybook_interior_pdf(
    book_dir: Path,
    spec: dict,
    out_pdf: Path,
    dpi: int = 300,
) -> dict:
    """Assemble full-color children's storybook interior PDF with local vector TTF text overlays."""
    trim = spec.get("trim", "8.5x8.5")
    bleed = bool(spec.get("bleed", True))
    tw_in, th_in = get_trim_in(trim)
    page_w_in = tw_in + (BLEED_IN if bleed else 0.0)
    page_h_in = th_in + (2 * BLEED_IN if bleed else 0.0)
    page_w_pt, page_h_pt = page_w_in * PT_PER_IN, page_h_in * PT_PER_IN

    raw_dir = book_dir / "02_pages_raw"
    exts = {".png", ".jpg", ".jpeg", ".webp"}
    images = sorted(p for p in raw_dir.iterdir() if p.is_file() and p.suffix.lower() in exts)
    if not images:
        raise FileNotFoundError(f"No page images found in {raw_dir}")

    story_path = book_dir / "00_prompts" / "story_text.json"
    story_entries = json.loads(story_path.read_text(encoding="utf-8")) if story_path.exists() else []
    story_by_page = {int(e["page"]): e for e in story_entries}

    font_name, font_path = _find_storybook_font()
    if font_name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(font_name, str(font_path)))

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(out_pdf), pagesize=(page_w_pt, page_h_pt), initialFontName=font_name)
    c.setTitle(spec.get("title", book_dir.name))
    c.setAuthor(spec.get("author", ""))

    target_px_w = round(page_w_in * dpi)
    target_px_h = round(page_h_in * dpi)
    gutter_safe_in = 0.5
    outer_safe_in = 0.375

    for idx, img_path in enumerate(images, start=1):
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            cropped = _crop_to_fill_rgb(rgb, page_w_in / page_h_in)
            sized = cropped.resize((target_px_w, target_px_h), Image.Resampling.LANCZOS)
        c.drawImage(ImageReader(sized), 0, 0, width=page_w_pt, height=page_h_pt)

        entry = story_by_page.get(idx)
        if entry and entry.get("text"):
            # Safe box respects recto (gutter left) vs verso (gutter right)
            is_recto = (idx % 2) == 1
            left_in = entry.get("left_in", gutter_safe_in if is_recto else outer_safe_in)
            right_in = entry.get("right_in", outer_safe_in if is_recto else gutter_safe_in)
            x_pt = float(left_in) * PT_PER_IN
            max_w_pt = page_w_pt - (float(left_in) + float(right_in)) * PT_PER_IN
            font_sz = float(entry.get("font_size", 20))
            leading = font_sz * 1.28
            lines = _wrap_text(c, entry["text"], font_name, font_sz, max_w_pt)

            zone = entry.get("zone", "bottom")
            if zone == "top":
                top_in = float(entry.get("top_in", 0.55))
                y_start = page_h_pt - top_in * PT_PER_IN - font_sz
            else:
                bot_in = float(entry.get("bottom_in", 0.55))
                y_start = bot_in * PT_PER_IN + (len(lines) - 1) * leading

            c.setFillColor(HexColor(entry.get("color", "#1E2A32")))
            c.setFont(font_name, font_sz)
            ty = y_start
            for line in lines:
                c.drawString(x_pt, ty, line)
                ty -= leading

        c.showPage()

    c.save()
    total_pages = len(pikepdf.open(out_pdf).pages)
    return {
        "output_pdf": str(out_pdf),
        "track": "childrens_storybook",
        "total_pages": total_pages,
        "dpi": dpi,
        "bleed": bleed,
        "page_size_in": [round(page_w_in, 4), round(page_h_in, 4)],
        "file_size_mb": round(out_pdf.stat().st_size / (1024 * 1024), 3),
    }


def build_interior(
    book_slug: str,
    track: str,
    dpi: int = 600,
    thicken_px: int = 0,
    despeckle_sqmm: float = 0.05,
    strip_color: bool = False,
    books_root: Path = BOOKS_ROOT,
) -> dict:
    book_dir = books_root / book_slug
    spec = json.loads((book_dir / "00_prompts" / "book_spec.json").read_text(encoding="utf-8"))
    out_pdf = book_dir / "03_final_export" / "interior.pdf"

    if track == "childrens_storybook":
        return build_storybook_interior_pdf(book_dir, spec, out_pdf, dpi=min(dpi, 300) if dpi == 600 else dpi)

    # Track A: coloring_book -> clean to 600 DPI 1-bit + lossless img2pdf/pikepdf
    raw_dir = book_dir / "02_pages_raw"
    clean_dir = book_dir / "03_final_export" / "_clean_1bit"
    if clean_dir.exists():
        shutil.rmtree(clean_dir)
    clean_dir.mkdir(parents=True, exist_ok=True)
    exts = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
    raw_files = sorted(p for p in raw_dir.iterdir() if p.is_file() and p.suffix.lower() in exts)
    if not raw_files:
        raise FileNotFoundError(f"No coloring art files found in {raw_dir}")

    for rf in raw_files:
        clean_single_image(
            src_path=rf,
            dst_path=clean_dir / f"{rf.stem}.png",
            trim=spec.get("trim", "8.5x8.5"),
            dpi=dpi,
            threshold_mode="otsu",
            despeckle_sqmm=despeckle_sqmm,
            thicken_px=thicken_px,
            vectorize=True,
            strip_color=strip_color,
        )

    return build_interior_pdf(
        clean_dir=clean_dir,
        output_pdf=out_pdf,
        trim=spec.get("trim", "8.5x8.5"),
        title=spec.get("title", book_slug),
        subtitle=spec.get("subtitle", ""),
        author=spec.get("author", ""),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Dual-track Amazon KDP Studio pipeline.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sc = sub.add_parser("scaffold")
    p_sc.add_argument("--slug", required=True)
    p_sc.add_argument("--track", required=True, choices=["coloring_book", "childrens_storybook"])
    p_sc.add_argument("--trim", default="8.5x8.5", choices=["8.5x8.5", "8.5x11"])
    p_sc.add_argument("--pages", required=True, type=int)
    p_sc.add_argument("--title", required=True)
    p_sc.add_argument("--subtitle", default="")
    p_sc.add_argument("--author", required=True)
    p_sc.add_argument("--language", default="en-US")
    p_sc.add_argument("--price", default=9.99, type=float)

    p_calc = sub.add_parser("calc")
    p_calc.add_argument("--trim", default="8.5x8.5", choices=["8.5x8.5", "8.5x11"])
    p_calc.add_argument("--pages", required=True, type=int)
    p_calc.add_argument("--paper", default="white", choices=["white", "cream", "standard_color", "premium_color"])
    p_calc.add_argument("--bleed", action="store_true")

    p_exp = sub.add_parser("export-batch")
    p_exp.add_argument("--book", required=True)
    p_exp.add_argument("--style-anchor", default=None, help="Ref filename in Drive/inputs/ for page_02..page_50")

    p_int = sub.add_parser("build-interior")
    p_int.add_argument("--book", required=True)
    p_int.add_argument("--track", required=True, choices=["coloring_book", "childrens_storybook"])
    p_int.add_argument("--dpi", default=600, type=int)
    p_int.add_argument("--thicken-px", default=0, type=int)
    p_int.add_argument("--despeckle-sqmm", default=0.05, type=float)
    p_int.add_argument("--strip-color", action="store_true")

    p_cov = sub.add_parser("build-cover")
    p_cov.add_argument("--book", required=True)
    p_cov.add_argument("--front-image", required=True, type=Path)
    p_cov.add_argument("--color-samples", nargs="*", default=[], type=Path)
    p_cov.add_argument("--samples", nargs="*", default=[], type=Path)
    p_cov.add_argument("--bg-color", default="#DFF2DF")
    p_cov.add_argument("--accent-color", default="#2C1B18")
    p_cov.add_argument("--cover-style", default="bubbly", choices=["classic", "full_bleed", "bubbly"])
    p_cov.add_argument("--pdfx", action="store_true")

    args = parser.parse_args()

    if args.cmd == "scaffold":
        d = scaffold_book(
            slug=args.slug,
            track=args.track,
            trim=args.trim,
            pages=args.pages,
            title=args.title,
            subtitle=args.subtitle,
            author=args.author,
            language=args.language,
            list_price_usd=args.price,
        )
        print(json.dumps({"scaffolded": str(d)}, indent=2))
    elif args.cmd == "calc":
        print(json.dumps(calculate_specs(args.trim, args.pages, args.paper, args.bleed), indent=2))
    elif args.cmd == "export-batch":
        p = export_batch_manifest(args.book, style_anchor=args.style_anchor)
        print(json.dumps({"manifest": str(p), "style_anchor": args.style_anchor}, indent=2))
    elif args.cmd == "build-interior":
        print(
            json.dumps(
                build_interior(
                    args.book,
                    args.track,
                    dpi=args.dpi,
                    thicken_px=args.thicken_px,
                    despeckle_sqmm=args.despeckle_sqmm,
                    strip_color=args.strip_color,
                ),
                indent=2,
            )
        )
    elif args.cmd == "build-cover":
        book_dir = BOOKS_ROOT / args.book
        spec = json.loads((book_dir / "00_prompts" / "book_spec.json").read_text(encoding="utf-8"))
        out_cov = book_dir / "03_final_export" / "cover.pdf"
        res = build_cover_pdf(
            trim=spec.get("trim", "8.5x8.5"),
            pages=int(spec["page_count"]),
            front_image=args.front_image,
            samples=args.samples,
            title=spec["title"],
            subtitle=spec.get("subtitle", ""),
            author=spec["author"],
            output_pdf=out_cov,
            bg_color=args.bg_color,
            accent_color=args.accent_color,
            paper=spec.get("paper", "white"),
            pdfx_cmyk=args.pdfx,
            full_bleed_front=args.cover_style in ("full_bleed", "bubbly"),
            cover_style=args.cover_style,
            color_samples=args.color_samples,
        )
        print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
