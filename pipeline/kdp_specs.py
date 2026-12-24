"""Amazon KDP December 2026 print, spine, barcode, and royalty specifications."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Tuple

PT_PER_IN = 72.0
BLEED_IN = 0.125
MIN_OUTSIDE_NO_BLEED_IN = 0.25
MIN_OUTSIDE_BLEED_IN = 0.375
MIN_LINE_WIDTH_PT = 0.75
BARCODE_WIDTH_IN = 2.0
BARCODE_HEIGHT_IN = 1.2
BARCODE_INSET_IN = 0.25
SPINE_CLEARANCE_EACH_SIDE_IN = 0.0625

# Verified KDP spine width multipliers (inches per page)
SPINE_MULTIPLIERS: Dict[str, float] = {
    "white": 0.002252,
    "cream": 0.0025,
    "groundwood": 0.00235,
    "color_premium": 0.002347,
    "premium_color": 0.002347,
    "standard_color": 0.002252,
}

# Supported large-trim coloring book sizes (inches)
# Each keeps a generous 0.5" safe margin on all four sides for interior art.
TRIM_SIZES: Dict[str, Tuple[float, float]] = {
    "8.5x11": (8.5, 11.0),
    "8.5x8.5": (8.5, 8.5),
}

ART_SAFE_MARGIN_IN = 0.5


@dataclass(frozen=True)
class CoverGeometry:
    trim: str
    page_count: int
    paper: str
    trim_w_in: float
    trim_h_in: float
    bleed_in: float
    spine_w_in: float
    total_w_in: float
    total_h_in: float
    allow_spine_text: bool
    spine_note: str

    @property
    def total_w_px_300(self) -> int:
        return round(self.total_w_in * 300)

    @property
    def total_h_px_300(self) -> int:
        return round(self.total_h_in * 300)


def get_trim_in(trim: str) -> Tuple[float, float]:
    if trim not in TRIM_SIZES:
        raise ValueError(f"Unsupported trim '{trim}'. Choose from: {sorted(TRIM_SIZES)}")
    return TRIM_SIZES[trim]


def get_art_box_in(trim: str, margin_in: float = ART_SAFE_MARGIN_IN) -> Tuple[float, float]:
    tw, th = get_trim_in(trim)
    return (tw - 2 * margin_in, th - 2 * margin_in)


def min_gutter_in(page_count: int) -> float:
    """Official KDP minimum inside (gutter) margin in inches."""
    if page_count <= 150:
        return 0.375
    if page_count <= 300:
        return 0.5
    if page_count <= 500:
        return 0.625
    if page_count <= 700:
        return 0.75
    return 0.875


def spine_width_in(page_count: int, paper: str = "white") -> float:
    if paper not in SPINE_MULTIPLIERS:
        raise ValueError(f"Unsupported paper '{paper}'. Choose from: {sorted(SPINE_MULTIPLIERS)}")
    return page_count * SPINE_MULTIPLIERS[paper]


def cover_dimensions_in(trim: str, page_count: int, paper: str = "white") -> CoverGeometry:
    tw, th = get_trim_in(trim)
    spine = spine_width_in(page_count, paper)
    total_w = BLEED_IN + tw + spine + tw + BLEED_IN
    total_h = th + 2 * BLEED_IN
    if page_count < 80:
        allow_spine = False
        note = "Spine text disallowed below 79-80 pages; leave blank."
    elif spine < 0.25:
        allow_spine = False
        usable = max(0.0, spine - 2 * SPINE_CLEARANCE_EACH_SIDE_IN)
        note = (
            f"Spine is tight ({spine:.3f} in; only {usable:.3f} in / {usable * 72:.1f} pt usable). "
            "Recommend leaving spine blank."
        )
    else:
        allow_spine = True
        note = "Spine text permitted with 0.0625 in clearance on each side."
    return CoverGeometry(
        trim=trim,
        page_count=page_count,
        paper=paper,
        trim_w_in=tw,
        trim_h_in=th,
        bleed_in=BLEED_IN,
        spine_w_in=spine,
        total_w_in=total_w,
        total_h_in=total_h,
        allow_spine_text=allow_spine,
        spine_note=note,
    )


def printing_cost_usd(page_count: int) -> float:
    """US Amazon.com Large-Trim B&W white-paper printing cost (verified Dec 2026)."""
    if page_count <= 110:
        return 2.84
    return 1.00 + 0.017 * page_count


def estimate_royalty(
    list_price_usd: float = 9.99,
    page_count: int = 104,
    tax_rate: float = 0.10,
) -> Dict[str, float]:
    """Calculate US KDP paperback royalty and net after US-Morocco treaty tax."""
    rate = 0.60 if list_price_usd >= 9.99 else 0.50
    print_cost = printing_cost_usd(page_count)
    gross = max(0.0, rate * list_price_usd - print_cost)
    net = gross * (1.0 - tax_rate)
    return {
        "list_price_usd": round(list_price_usd, 2),
        "royalty_rate": rate,
        "print_cost_usd": round(print_cost, 2),
        "gross_royalty_usd": round(gross, 2),
        "us_tax_rate": tax_rate,
        "net_royalty_usd": round(net, 2),
    }


def find_system_ttf(bold: bool = False) -> Tuple[str, Path]:
    """Return a verified Windows TTF font name and path for ReportLab embedding."""
    fonts_dir = Path(r"C:\Windows\Fonts")
    candidates = (
        [
            ("ArialBold", fonts_dir / "arialbd.ttf"),
            ("SegoeUIBold", fonts_dir / "segoeuib.ttf"),
            ("CalibriBold", fonts_dir / "calibrib.ttf"),
            ("GeorgiaBold", fonts_dir / "georgiab.ttf"),
        ]
        if bold
        else [
            ("ArialRegular", fonts_dir / "arial.ttf"),
            ("SegoeUIRegular", fonts_dir / "segoeui.ttf"),
            ("CalibriRegular", fonts_dir / "calibri.ttf"),
            ("GeorgiaRegular", fonts_dir / "georgia.ttf"),
        ]
    )
    for name, path in candidates:
        if path.exists():
            return name, path
    raise FileNotFoundError(
        "No standard Windows TTF font found in C:\\Windows\\Fonts for PDF embedding."
    )
