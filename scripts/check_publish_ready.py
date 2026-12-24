"""Blocking Phase 5 KDP pre-publish compliance validator.

Requires:
1. 03_final_export/qa_report.json exists, overall_pass == true, AND human_approved === true
2. 03_final_export/publish_checklist.json passes all compliance, license, IP, metadata & price gates
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
BOOKS_ROOT = REPO_ROOT / "01_BOOKS"


def validate_publish_ready(book_slug: str, books_root: Path = BOOKS_ROOT) -> Tuple[bool, List[str]]:
    book_dir = books_root / book_slug
    exp_dir = book_dir / "03_final_export"
    qa_path = exp_dir / "qa_report.json"
    chk_path = exp_dir / "publish_checklist.json"

    failures: List[str] = []

    if not qa_path.exists():
        failures.append(f"Missing qa_report.json at {qa_path}")
    else:
        qa = json.loads(qa_path.read_text(encoding="utf-8"))
        if qa.get("overall_pass") is not True:
            failures.append("qa_report.json: overall_pass is not true")
        if qa.get("human_approved") is not True:
            failures.append(
                f"qa_report.json: human_approved is {qa.get('human_approved')!r} (must be manually set to true)"
            )

    if not chk_path.exists():
        failures.append(f"Missing publish_checklist.json at {chk_path}")
    else:
        chk = json.loads(chk_path.read_text(encoding="utf-8"))
        track = chk.get("track", "coloring_book")
        required_true = [
            "ai_disclosure_prepared",
            "commercial_licenses_verified",
            "ip_trademark_cleared",
            "metadata_complete",
            "price_meets_60pct_cliff",
        ]
        if track == "coloring_book":
            required_true.append("low_content_unchecked")
        if track == "childrens_storybook":
            required_true.append("reading_age_set")

        for field in required_true:
            if chk.get(field) is not True:
                failures.append(f"publish_checklist.json: '{field}' must be true")

        chars = int(chk.get("title_subtitle_chars", 0))
        if chars >= 200 or chars <= 0:
            failures.append(f"publish_checklist.json: title_subtitle_chars={chars} (must be 1..199)")

        price = float(chk.get("list_price_usd", 0.0))
        if price < 9.99:
            failures.append(f"publish_checklist.json: list_price_usd=${price:.2f} below $9.99 60% royalty floor")

    return (len(failures) == 0), failures


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate KDP book is ready for manual upload.")
    parser.add_argument("--book", required=True)
    args = parser.parse_args()

    ok, failures = validate_publish_ready(args.book)
    if ok:
        print(f"PUBLISH READY PASS: {args.book} (proceed with 100% manual KDP Bookshelf upload)")
        sys.exit(0)
    print(f"PUBLISH READY BLOCKED: {args.book}")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)


if __name__ == "__main__":
    main()
