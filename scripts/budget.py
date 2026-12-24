"""Stdlib-only single source of truth for pricing, $10 credit slice ledger, and YES gate."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LEDGER_PATH = REPO_ROOT / "memory-bank" / "api_spend_log.json"

DEFAULT_MAX_COST_USD = 2.00
ACTIVE_CREDIT_SLICE_USD = 10.00
PRICING_DATE = "2026-12-21"

# Verified Nano Banana 3 (gemini-nano-banana-3) per-image API pricing
NANO_BANANA_3_USD_BY_SIZE: Dict[str, float] = {
    "1K": 0.0336,
    "2K": 0.0504,
    "4K": 0.1130,
    "8K": 0.3402,
}


def redact_secret(text: str, secret: Optional[str]) -> str:
    """Replace any occurrence of secret token/key with [REDACTED]."""
    if not text or not secret:
        return text
    return text.replace(secret, "[REDACTED]")


def estimate_nano_banana_usd(image_size: str, count: int = 1) -> float:
    size = image_size.upper()
    if size not in NANO_BANANA_3_USD_BY_SIZE:
        raise ValueError(f"Unsupported image_size '{image_size}'. Choose from {sorted(NANO_BANANA_3_USD_BY_SIZE)}")
    return round(NANO_BANANA_3_USD_BY_SIZE[size] * max(1, int(count)), 4)


def load_ledger(ledger_path: Path = DEFAULT_LEDGER_PATH) -> dict:
    if not ledger_path.exists():
        return {
            "credit_slice_usd": ACTIVE_CREDIT_SLICE_USD,
            "total_spent_usd": 0.0,
            "calls": [],
        }
    return json.loads(ledger_path.read_text(encoding="utf-8"))


def save_ledger(data: dict, ledger_path: Path = DEFAULT_LEDGER_PATH) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def log_spend(entry: dict, ledger_path: Path = DEFAULT_LEDGER_PATH) -> dict:
    ledger = load_ledger(ledger_path)
    entry_copy = dict(entry)
    entry_copy.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
    est_usd = float(entry_copy.get("est_usd", 0.0))
    ledger.setdefault("calls", []).append(entry_copy)
    ledger["total_spent_usd"] = round(float(ledger.get("total_spent_usd", 0.0)) + est_usd, 4)
    save_ledger(ledger, ledger_path)
    return ledger


def print_quote_table(item: str, provider: str, count: int, resolution: str, est_usd: float, spent: float, slice_usd: float) -> None:
    rem = round(slice_usd - spent, 4)
    print("+--------------------------------------------------------------+")
    print("| KDP STUDIO COST QUOTE (DRY-RUN BY DEFAULT)                   |")
    print("+----------------------+---------------------------------------+")
    print(f"| Item                 | {item[:37]:<37} |")
    print(f"| Provider             | {provider[:37]:<37} |")
    print(f"| Count / Resolution   | {f'{count} x {resolution}'[:37]:<37} |")
    print(f"| Estimated USD        | {f'${est_usd:.4f}'[:37]:<37} |")
    print(f"| Active Slice Spent   | {f'${spent:.4f} / ${slice_usd:.2f} (rem ${rem:.4f})'[:37]:<37} |")
    print(f"| Pricing Verified     | {PRICING_DATE:<37} |")
    print("+----------------------+---------------------------------------+")


def check_and_confirm_paid_spend(
    est_usd: float,
    item: str,
    provider: str = "gemini_api_nano_banana_3",
    count: int = 1,
    resolution: str = "2K",
    confirm: bool = False,
    dry_run: bool = False,
    max_cost_usd: float = DEFAULT_MAX_COST_USD,
    ledger_path: Path = DEFAULT_LEDGER_PATH,
    input_fn: Callable[[str], str] = input,
) -> bool:
    """Enforce the 4-stage paid spend guard in strict order:
    1. Dry-run by default (no --confirm or --dry-run set -> quote & return False)
    2. Per-run cap (est_usd <= max_cost_usd)
    3. Cumulative credit slice cap (spent + est_usd <= credit_slice_usd)
    4. Exact typed 'YES' interactive confirmation
    """
    ledger = load_ledger(ledger_path)
    spent = float(ledger.get("total_spent_usd", 0.0))
    slice_usd = float(ledger.get("credit_slice_usd", ACTIVE_CREDIT_SLICE_USD))

    print_quote_table(item, provider, count, resolution, est_usd, spent, slice_usd)

    # Gate 1: Dry-run default
    if dry_run or not confirm:
        print("DRY-RUN: No paid API call executed ($0.00 spent). Re-run with --confirm to proceed.")
        return False

    # Gate 2: Per-run cap
    if est_usd > max_cost_usd:
        raise RuntimeError(
            f"BLOCKED by per-run cap: estimated ${est_usd:.4f} > max-cost ${max_cost_usd:.2f}"
        )

    # Gate 3: Cumulative $10 credit slice cap
    if spent + est_usd > slice_usd:
        raise RuntimeError(
            f"BLOCKED by credit slice cap: ${spent:.4f} + ${est_usd:.4f} > ${slice_usd:.2f} slice"
        )

    # Gate 4: Explicit typed YES confirmation
    answer = input_fn(f"Type YES to authorize spending ${est_usd:.4f} for '{item}': ").strip()
    if answer != "YES":
        print("CANCELLED: Typed confirmation was not 'YES' ($0.00 spent).")
        return False

    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="KDP Studio budget ledger & pricing guard.")
    parser.add_argument("--summary", action="store_true", help="Print active slice spend summary")
    parser.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER_PATH)
    args = parser.parse_args()

    ledger = load_ledger(args.ledger)
    spent = float(ledger.get("total_spent_usd", 0.0))
    slice_usd = float(ledger.get("credit_slice_usd", ACTIVE_CREDIT_SLICE_USD))
    calls = ledger.get("calls", [])
    summary = {
        "pricing_date": PRICING_DATE,
        "credit_slice_usd": slice_usd,
        "total_spent_usd": round(spent, 4),
        "remaining_usd": round(slice_usd - spent, 4),
        "total_calls": len(calls),
        "nano_banana_3_usd_by_size": NANO_BANANA_3_USD_BY_SIZE,
    }
    print(json.dumps(summary, indent=2))
    sys.exit(0)


if __name__ == "__main__":
    main()
