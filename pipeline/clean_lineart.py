"""Deterministic line-art cleaner, vectorizer (vtracer -> resvg), and 600 DPI 1-bit KDP framer.

Transforms raw 1K/2K AI coloring page drafts into razor-sharp, 0%-gray, 1-bit monochrome
PNGs centered cleanly inside KDP's 0.5" safe margins.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import tempfile
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
import resvg
import vtracer
from PIL import Image, ImageOps
from skimage.filters import threshold_sauvola

try:
    from pipeline.kdp_specs import ART_SAFE_MARGIN_IN, get_art_box_in, get_trim_in
except ImportError:
    from kdp_specs import ART_SAFE_MARGIN_IN, get_art_box_in, get_trim_in

Image.MAX_IMAGE_PIXELS = None


def _open_as_grayscale_array(
    src_path: Path,
    strip_color: bool = False,
    color_chroma_thresh: int = 22,
) -> np.ndarray:
    """Open image, honor EXIF orientation, flatten alpha on white, and return uint8 grayscale.

    When strip_color=True, strongly tinted non-black pixels (watercolor washes, warm tints)
    are cleared to pure white (#FFFFFF) before grayscale conversion so dark neutral marker
    outlines survive cleanly without turning fills into solid black blobs.
    """
    with Image.open(src_path) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            rgba = im.convert("RGBA")
            bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            rgb_im = Image.alpha_composite(bg, rgba).convert("RGB")
        else:
            rgb_im = im.convert("RGB")

        if strip_color:
            rgb = np.array(rgb_im, dtype=np.uint8)
            max_c = rgb.max(axis=2)
            min_c = rgb.min(axis=2)
            chroma = max_c - min_c
            color_mask = (chroma >= color_chroma_thresh) & (max_c >= 55)
            rgb[color_mask] = 255
            return np.array(Image.fromarray(rgb, mode="RGB").convert("L"), dtype=np.uint8)

        return np.array(rgb_im.convert("L"), dtype=np.uint8)


def _binarize(
    gray: np.ndarray,
    mode: str,
    fixed_cutoff: int,
    max_otsu_cutoff: Optional[int] = None,
) -> np.ndarray:
    """Return uint8 binary array strictly in {0, 255} (0=black ink, 255=white paper)."""
    if mode == "otsu":
        blurred = cv2.GaussianBlur(gray, (3, 3), 0)
        otsu_t, bw = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
        if max_otsu_cutoff is not None and otsu_t > max_otsu_cutoff:
            _, bw = cv2.threshold(blurred, max_otsu_cutoff, 255, cv2.THRESH_BINARY)
        return bw.astype(np.uint8)
    if mode == "sauvola":
        # Window size must be odd and smaller than the shortest image dimension
        min_dim = min(gray.shape[:2])
        win = max(15, min(31, (min_dim // 16) | 1))
        thresh = threshold_sauvola(gray, window_size=win, k=0.2)
        return np.where(gray > thresh, 255, 0).astype(np.uint8)
    if mode == "fixed":
        return np.where(gray >= fixed_cutoff, 255, 0).astype(np.uint8)
    raise ValueError(f"Unsupported threshold mode: {mode}")


def _despeckle(bw: np.ndarray, min_area_px: int) -> np.ndarray:
    """Remove tiny isolated black ink islands (AI dust / JPEG specks) below min_area_px."""
    if min_area_px <= 0:
        return bw
    fg = (bw == 0).astype(np.uint8)
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    clean_fg = np.zeros_like(fg)
    for label_id in range(1, num_labels):
        if stats[label_id, cv2.CC_STAT_AREA] >= min_area_px:
            clean_fg[labels == label_id] = 1
    return np.where(clean_fg > 0, 0, 255).astype(np.uint8)


def _morphology(bw: np.ndarray, close_px: int, thicken_px: int) -> np.ndarray:
    """Optionally bridge tiny gaps (closing) and thicken strokes (dilation on ink mask)."""
    fg = (bw == 0).astype(np.uint8) * 255
    if close_px > 0:
        k = close_px if close_px % 2 == 1 else close_px + 1
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
        fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, kernel)
    if thicken_px > 0:
        k = thicken_px * 2 + 1
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
        fg = cv2.dilate(fg, kernel, iterations=1)
    return np.where(fg > 0, 0, 255).astype(np.uint8)


def _crop_to_ink_bbox(bw: np.ndarray, pad_ratio: float = 0.02) -> np.ndarray:
    """Tight-crop pure white outer padding around the ink artwork so scaling fills the safe box."""
    ys, xs = np.where(bw == 0)
    if len(xs) == 0:
        return bw
    h, w = bw.shape
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    pad = max(4, int(round(max(x1 - x0, y1 - y0) * pad_ratio)))
    x0 = max(0, x0 - pad)
    y0 = max(0, y0 - pad)
    x1 = min(w, x1 + pad)
    y1 = min(h, y1 + pad)
    return bw[y0:y1, x0:x1]


def _vectorize_and_rasterize(
    bw: np.ndarray,
    target_box_w: int,
    target_box_h: int,
    svg_save_path: Optional[Path] = None,
    filter_speckle: int = 4,
    simplify: Optional[float] = 1.0,
) -> np.ndarray:
    """Trace cleaned binary art with vtracer 1.0.0 and rasterize smoothly via resvg 0.2.0."""
    with tempfile.TemporaryDirectory() as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        in_png = tmp_dir / "clean_in.png"
        out_svg = svg_save_path if svg_save_path is not None else (tmp_dir / "traced.svg")
        out_svg.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(bw, mode="L").save(in_png)

        cfg = vtracer.Config.bw()
        cfg.mode = "spline"
        cfg.filter_speckle = filter_speckle
        if simplify is not None:
            cfg.simplify = simplify
        vtracer.convert_file(str(in_png), str(out_svg), config=cfg)

        svg_text = out_svg.read_text(encoding="utf-8")
        # resvg 0.2.0 uses the SVG root width/height as the output canvas size,
        # so scale via explicit width/height + viewBox and render with identity transform.
        m_w = re.search(r'<svg\b[^>]*\bwidth="([0-9.]+)"', svg_text)
        m_h = re.search(r'<svg\b[^>]*\bheight="([0-9.]+)"', svg_text)
        if not m_w or not m_h:
            raise RuntimeError("vtracer produced an SVG missing width/height attributes.")
        src_w = float(m_w.group(1))
        src_h = float(m_h.group(1))
        if src_w <= 0 or src_h <= 0:
            raise RuntimeError("vtracer produced an SVG with zero dimensions.")
        scale = min(target_box_w / src_w, target_box_h / src_h)
        out_w = max(1, int(round(src_w * scale)))
        out_h = max(1, int(round(src_h * scale)))

        def _rewrite_svg_tag(match: re.Match[str]) -> str:
            tag = match.group(0)
            tag = re.sub(r'\bwidth="[^"]+"', f'width="{out_w}"', tag, count=1)
            tag = re.sub(r'\bheight="[^"]+"', f'height="{out_h}"', tag, count=1)
            if "viewBox=" not in tag:
                tag = tag[:-1] + f' viewBox="0 0 {src_w:g} {src_h:g}">'
            return tag

        scaled_svg = re.sub(r"<svg\b[^>]*>", _rewrite_svg_tag, svg_text, count=1)
        opts = resvg.usvg.Options.default()
        tree = resvg.usvg.Tree.from_str(scaled_svg, opts)
        # resvg 0.2.0 expects a row-major 2x3 affine matrix tuple: (sx, kx, tx, ky, sy, ty)
        png_bytes = resvg.render(tree, (1.0, 0.0, 0.0, 0.0, 1.0, 0.0))

        with Image.open(io.BytesIO(png_bytes)) as rendered:
            rgba = rendered.convert("RGBA")
            bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            gray = np.array(Image.alpha_composite(bg, rgba).convert("L"), dtype=np.uint8)
            return np.where(gray < 128, 0, 255).astype(np.uint8)


def _upscale_lanczos(bw: np.ndarray, target_box_w: int, target_box_h: int) -> np.ndarray:
    """Fallback high-quality Lanczos upscale followed by crisp hard thresholding."""
    h, w = bw.shape
    scale = min(target_box_w / w, target_box_h / h)
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    im = Image.fromarray(bw, mode="L").resize((nw, nh), Image.Resampling.LANCZOS)
    gray = np.array(im, dtype=np.uint8)
    return np.where(gray < 128, 0, 255).astype(np.uint8)


def clean_single_image(
    src_path: Path,
    dst_path: Path,
    trim: str = "8.5x11",
    dpi: int = 600,
    threshold_mode: str = "otsu",
    fixed_cutoff: int = 160,
    despeckle_sqmm: float = 0.05,
    close_px: int = 0,
    thicken_px: int = 0,
    vectorize: bool = True,
    save_svg: bool = False,
    crop_watermark_margin: float = 0.0,
    safe_margin_in: float = ART_SAFE_MARGIN_IN,
    tight_crop: bool = True,
    strip_color: bool = False,
    color_chroma_thresh: int = 22,
) -> dict:
    """Clean one coloring page image and write a pure 1-bit trim-sized PNG at target DPI."""
    gray = _open_as_grayscale_array(
        src_path,
        strip_color=strip_color,
        color_chroma_thresh=color_chroma_thresh,
    )
    src_h, src_w = gray.shape

    # Optional edge trim (e.g., 0.04 strips faint corner sparkles near borders)
    if crop_watermark_margin > 0.0:
        mh = int(round(src_h * crop_watermark_margin))
        mw = int(round(src_w * crop_watermark_margin))
        if src_h - 2 * mh > 10 and src_w - 2 * mw > 10:
            gray = gray[mh : src_h - mh, mw : src_w - mw]

    bw = _binarize(
        gray,
        threshold_mode,
        fixed_cutoff,
        max_otsu_cutoff=150 if strip_color else None,
    )

    # Scale despeckle threshold proportionally to source DPI against art box
    art_w_in, art_h_in = get_art_box_in(trim, safe_margin_in)
    est_src_dpi = max(72.0, min(gray.shape[1] / art_w_in, gray.shape[0] / art_h_in))
    px_per_mm = est_src_dpi / 25.4
    min_area_px = int(round(despeckle_sqmm * (px_per_mm ** 2)))
    # Clamp conservatively so small eyes/dots inside Bold & Easy characters remain intact
    min_area_px = max(0, min(min_area_px, 40))

    bw = _despeckle(bw, min_area_px)
    bw = _morphology(bw, close_px=close_px, thicken_px=thicken_px)

    if tight_crop:
        bw = _crop_to_ink_bbox(bw, pad_ratio=0.02)

    trim_w_in, trim_h_in = get_trim_in(trim)
    canvas_w = round(trim_w_in * dpi)
    canvas_h = round(trim_h_in * dpi)
    box_w = round(art_w_in * dpi)
    box_h = round(art_h_in * dpi)

    svg_path = (dst_path.parent / "svg" / f"{dst_path.stem}.svg") if (vectorize and save_svg) else None

    if vectorize:
        art_bw = _vectorize_and_rasterize(bw, box_w, box_h, svg_save_path=svg_path)
    else:
        art_bw = _upscale_lanczos(bw, box_w, box_h)

    # Place centered on pure white trim-sized canvas
    full = np.full((canvas_h, canvas_w), 255, dtype=np.uint8)
    ah, aw = art_bw.shape
    if ah > box_h or aw > box_w:
        scale = min(box_w / aw, box_h / ah)
        nw = max(1, int(round(aw * scale)))
        nh = max(1, int(round(ah * scale)))
        art_bw = np.where(
            np.array(Image.fromarray(art_bw, mode="L").resize((nw, nh), Image.Resampling.NEAREST)) < 128,
            0,
            255,
        ).astype(np.uint8)
        ah, aw = art_bw.shape

    x0 = (canvas_w - aw) // 2
    y0 = (canvas_h - ah) // 2
    full[y0 : y0 + ah, x0 : x0 + aw] = art_bw

    # Strict 1-bit monochrome export (mode="1", 0% gray guaranteed)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    im_1bit = Image.fromarray(full, mode="L").convert("1", dither=Image.Dither.NONE)
    im_1bit.save(dst_path, format="PNG", dpi=(dpi, dpi))

    ink_pct = float(np.mean(full == 0) * 100.0)
    gray_pct = float(np.mean((full > 0) & (full < 255)) * 100.0)

    return {
        "input": str(src_path),
        "output": str(dst_path),
        "src_px": [src_w, src_h],
        "out_px": [canvas_w, canvas_h],
        "dpi": dpi,
        "vectorized": vectorize,
        "svg": str(svg_path) if svg_path else None,
        "despeckle_min_area_px": min_area_px,
        "ink_pct": round(ink_pct, 2),
        "gray_pct": round(gray_pct, 4),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean, vectorize, and frame line art to 600 DPI 1-bit PNG.")
    parser.add_argument("--input", required=True, type=Path, help="Input image file or folder")
    parser.add_argument("--output", required=True, type=Path, help="Output folder")
    parser.add_argument("--trim", default="8.5x11", choices=["8.5x11", "8.5x8.5"])
    parser.add_argument("--dpi", default=600, type=int)
    parser.add_argument("--threshold-mode", default="otsu", choices=["otsu", "sauvola", "fixed"])
    parser.add_argument("--fixed-cutoff", default=160, type=int)
    parser.add_argument("--despeckle-sqmm", default=0.05, type=float)
    parser.add_argument("--close-px", default=0, type=int)
    parser.add_argument("--thicken-px", default=0, type=int)
    parser.add_argument("--vectorize", dest="vectorize", action="store_true", default=True)
    parser.add_argument("--no-vectorize", dest="vectorize", action="store_false")
    parser.add_argument("--save-svg", action="store_true")
    parser.add_argument("--crop-watermark-margin", default=0.0, type=float)
    parser.add_argument("--no-tight-crop", dest="tight_crop", action="store_false", default=True)
    parser.add_argument("--strip-color", action="store_true", help="Strip tinted non-black watercolor fills to white")
    parser.add_argument("--color-chroma-thresh", default=22, type=int, help="Min RGB channel spread to strip as color")
    args = parser.parse_args()

    exts = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
    if args.input.is_file():
        files = [args.input]
    else:
        files = sorted(p for p in args.input.iterdir() if p.is_file() and p.suffix.lower() in exts)

    if not files:
        raise FileNotFoundError(f"No supported image files found at {args.input}")

    results = []
    for f in files:
        out_file = args.output / f"{f.stem}.png"
        info = clean_single_image(
            src_path=f,
            dst_path=out_file,
            trim=args.trim,
            dpi=args.dpi,
            threshold_mode=args.threshold_mode,
            fixed_cutoff=args.fixed_cutoff,
            despeckle_sqmm=args.despeckle_sqmm,
            close_px=args.close_px,
            thicken_px=args.thicken_px,
            vectorize=args.vectorize,
            save_svg=args.save_svg,
            crop_watermark_margin=args.crop_watermark_margin,
            tight_crop=args.tight_crop,
            strip_color=args.strip_color,
            color_chroma_thresh=args.color_chroma_thresh,
        )
        results.append(info)

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
