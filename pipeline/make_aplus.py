"""Generate Amazon KDP A+ Content RGB PNG modules (970x600 px, < 2 MB, zero promos/prices/reviews)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import List

from PIL import Image, ImageDraw, ImageFont

try:
    from pipeline.kdp_specs import find_system_ttf
except ImportError:
    from kdp_specs import find_system_ttf

Image.MAX_IMAGE_PIXELS = None

MODULE_W = 970
MODULE_H = 600
MAX_BYTES = 2 * 1024 * 1024


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    _, path = find_system_ttf(bold=bold)
    return ImageFont.truetype(str(path), size=size)


def _open_rgb_thumb(path: Path, box_w: int, box_h: int) -> Image.Image:
    with Image.open(path) as im:
        rgb = im.convert("RGB")
        rgb.thumbnail((box_w, box_h), Image.Resampling.LANCZOS)
        return rgb


def _save_under_2mb(img: Image.Image, out_path: Path) -> int:
    img.save(out_path, format="PNG", optimize=True, dpi=(72, 72))
    size = out_path.stat().st_size
    if size >= MAX_BYTES:
        raise RuntimeError(f"{out_path.name} exceeded Amazon A+ 2 MB cap ({size} bytes).")
    return size


def _draw_showcase_module(
    pages: List[Path],
    headline: str,
    caption: str,
    bg_hex: str,
    accent_hex: str,
    out_path: Path,
) -> dict:
    canvas = Image.new("RGB", (MODULE_W, MODULE_H), bg_hex)
    draw = ImageDraw.Draw(canvas)

    title_font = _load_font(34, bold=True)
    cap_font = _load_font(19, bold=False)

    tb = draw.textbbox((0, 0), headline, font=title_font)
    draw.text(((MODULE_W - (tb[2] - tb[0])) // 2, 28), headline, fill=accent_hex, font=title_font)

    cb = draw.textbbox((0, 0), caption, font=cap_font)
    draw.text(((MODULE_W - (cb[2] - cb[0])) // 2, 74), caption, fill="#2A343D", font=cap_font)

    n = len(pages)
    margin_x = 42
    gap = 24
    top_y = 122
    avail_h = MODULE_H - top_y - 36
    card_w = (MODULE_W - 2 * margin_x - (n - 1) * gap) // n

    for idx, p in enumerate(pages):
        x0 = margin_x + idx * (card_w + gap)
        y0 = top_y
        # Subtle shadow
        draw.rectangle([x0 + 5, y0 + 5, x0 + card_w + 5, y0 + avail_h + 5], fill="#D8E2EA")
        # White card
        draw.rectangle([x0, y0, x0 + card_w, y0 + avail_h], fill="#FFFFFF", outline=accent_hex, width=2)
        thumb = _open_rgb_thumb(p, card_w - 20, avail_h - 20)
        tx = x0 + (card_w - thumb.width) // 2
        ty = y0 + (avail_h - thumb.height) // 2
        canvas.paste(thumb, (tx, ty))

    size = _save_under_2mb(canvas, out_path)
    return {"file": str(out_path), "width": MODULE_W, "height": MODULE_H, "bytes": size}


def make_aplus_modules(
    clean_dir: Path,
    output_dir: Path,
    title: str,
    bg_hex: str = "#F4F8FB",
    accent_hex: str = "#1E4E68",
    color_hero: Path | None = None,
) -> List[dict]:
    files = sorted(
        p for p in clean_dir.iterdir() if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"}
    )
    if not files:
        raise FileNotFoundError(f"No images found in {clean_dir}")

    output_dir.mkdir(parents=True, exist_ok=True)
    outputs: List[dict] = []

    # Module 1: Hero Banner (optional vibrant color inspiration + crisp B&W coloring page)
    hero = Image.new("RGB", (MODULE_W, MODULE_H), bg_hex)
    draw = ImageDraw.Draw(hero)
    h_font = _load_font(38, bold=True)
    b_font = _load_font(19, bold=False)
    tag_font = _load_font(14, bold=True)

    draw.rectangle([0, 0, 14, MODULE_H], fill=accent_hex)
    draw.text((46, 130), title[:30], fill=accent_hex, font=h_font)
    bullets = [
        "Single-sided coloring pages",
        "Crisp bold outlines for easy coloring",
        "Large open spaces for pencils or markers",
        "Color inspiration on the full-color cover",
    ]
    y = 205
    for b in bullets:
        draw.ellipse([50, y + 7, 60, y + 17], fill=accent_hex)
        draw.text((72, y), b, fill="#26313A", font=b_font)
        y += 40

    if color_hero is not None and color_hero.exists():
        # Side-by-side Color Cover Preview + B&W Interior Page
        cw, ch = 225, 290
        cx1, cy1 = 468, 128
        cx2, cy2 = 712, 166
        # Color card
        draw.rectangle([cx1 + 5, cy1 + 5, cx1 + cw + 5, cy1 + ch + 5], fill="#C9DCE6")
        draw.rectangle([cx1, cy1, cx1 + cw, cy1 + ch], fill="#FFFFFF", outline=accent_hex, width=2)
        cthumb = _open_rgb_thumb(color_hero, cw - 12, ch - 34)
        hero.paste(cthumb, (cx1 + (cw - cthumb.width) // 2, cy1 + 10))
        lbl1 = "COLOR INSPIRATION"
        tb1 = draw.textbbox((0, 0), lbl1, font=tag_font)
        draw.text((cx1 + (cw - (tb1[2] - tb1[0])) // 2, cy1 + ch - 26), lbl1, fill=accent_hex, font=tag_font)

        # B&W interior card
        draw.rectangle([cx2 + 5, cy2 + 5, cx2 + cw + 5, cy2 + ch + 5], fill="#C9DCE6")
        draw.rectangle([cx2, cy2, cx2 + cw, cy2 + ch], fill="#FFFFFF", outline=accent_hex, width=2)
        bwthumb = _open_rgb_thumb(files[0], cw - 16, ch - 38)
        hero.paste(bwthumb, (cx2 + (cw - bwthumb.width) // 2, cy2 + (ch - 28 - bwthumb.height) // 2))
        lbl2 = "B&W INTERIOR PAGE"
        tb2 = draw.textbbox((0, 0), lbl2, font=tag_font)
        draw.text((cx2 + (cw - (tb2[2] - tb2[0])) // 2, cy2 + ch - 26), lbl2, fill=accent_hex, font=tag_font)
    else:
        card_x, card_y, card_w, card_h = 540, 56, 376, 488
        draw.rectangle([card_x + 6, card_y + 6, card_x + card_w + 6, card_y + card_h + 6], fill="#D8E2EA")
        draw.rectangle([card_x, card_y, card_x + card_w, card_y + card_h], fill="#FFFFFF", outline=accent_hex, width=2)
        thumb = _open_rgb_thumb(files[0], card_w - 24, card_h - 24)
        hero.paste(thumb, (card_x + (card_w - thumb.width) // 2, card_y + (card_h - thumb.height) // 2))

    m1_path = output_dir / "aplus_01_hero.png"
    outputs.append({"file": str(m1_path), "width": MODULE_W, "height": MODULE_H, "bytes": _save_under_2mb(hero, m1_path)})

    # Module 2: 3-page interior preview spread
    spread1 = files[1:4] if len(files) >= 4 else files[: min(3, len(files))]
    outputs.append(
        _draw_showcase_module(
            spread1,
            "Inside the Coloring Book",
            "Every illustration is carefully formatted with generous white margins.",
            bg_hex,
            accent_hex,
            output_dir / "aplus_02_spread_a.png",
        )
    )

    # Module 3: 3-page variety spread
    spread2 = files[4:7] if len(files) >= 7 else files[-min(3, len(files)) :]
    outputs.append(
        _draw_showcase_module(
            spread2,
            "Bold Lines, Relaxed Coloring",
            "High-contrast black-and-white artwork printed on white paper.",
            bg_hex,
            accent_hex,
            output_dir / "aplus_03_spread_b.png",
        )
    )
    return outputs


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Amazon A+ Content PNG modules.")
    parser.add_argument("--clean-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--title", required=True)
    parser.add_argument("--bg-color", default="#F4F8FB")
    parser.add_argument("--accent-color", default="#1E4E68")
    parser.add_argument("--color-hero", default=None, type=Path, help="Optional color cover image for side-by-side preview")
    args = parser.parse_args()

    res = make_aplus_modules(
        clean_dir=args.clean_dir,
        output_dir=args.output_dir,
        title=args.title,
        bg_hex=args.bg_color,
        accent_hex=args.accent_color,
        color_hero=args.color_hero,
    )
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
