"""Approval-gated Nano Banana 3 (gemini-nano-banana-3) API image generator.

Dry-run by default ($0.00). Imports google.genai ONLY after passing all 4 budget.py gates
(dry-run -> max-cost -> $10 credit slice -> exact typed 'YES').
Outputs are isolated inside 01_BOOKS/<BOOK_SLUG>/04_api_generated/images/.
"""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import budget  # noqa: E402

VALID_ASPECTS = ("1:1", "2:3", "3:4", "4:5", "16:9", "9:16")
VALID_RESOLUTIONS = ("1K", "2K", "4K", "8K")
VALID_THINKING = ("minimal", "medium", "high")
MODEL_ID = "gemini-nano-banana-3"


def _encode_ref(path: Path) -> dict:
    mime, _ = mimetypes.guess_type(str(path))
    if not mime:
        mime = "image/png"
    return {
        "type": "image",
        "mime_type": mime,
        "data": base64.b64encode(path.read_bytes()).decode("ascii"),
    }


def _extract_image_bytes(response) -> bytes:
    for cand in getattr(response, "candidates", []) or []:
        content = getattr(cand, "content", None)
        for part in getattr(content, "parts", []) or []:
            inline = getattr(part, "inline_data", None)
            data = getattr(inline, "data", None) if inline is not None else None
            if data:
                if isinstance(data, (bytes, bytearray)):
                    return bytes(data)
                return base64.b64decode(data)
    out_img = getattr(response, "output_image", None)
    if out_img is not None and getattr(out_img, "data", None):
        raw = out_img.data
        return bytes(raw) if isinstance(raw, (bytes, bytearray)) else base64.b64decode(raw)
    for step in getattr(response, "steps", []) or []:
        if getattr(step, "type", "") == "model_output":
            for item in getattr(step, "content", []) or []:
                if getattr(item, "type", "") == "image" and getattr(item, "data", None):
                    raw = item.data
                    return bytes(raw) if isinstance(raw, (bytes, bytearray)) else base64.b64decode(raw)
    raise RuntimeError("No image bytes found in Gemini response.")


def _run_jobs(
    jobs: List[dict],
    book: str,
    confirm: bool,
    dry_run: bool,
    max_cost: float,
    model_id: str = MODEL_ID,
    books_root: Path = REPO_ROOT / "01_BOOKS",
) -> int:
    total_count = 0
    total_usd = 0.0
    for j in jobs:
        res = str(j.get("resolution", "2K")).upper()
        aspect = str(j.get("aspect", "1:1"))
        count = int(j.get("count", 1))
        if res not in VALID_RESOLUTIONS:
            raise ValueError(f"Invalid resolution '{res}'. Valid: {VALID_RESOLUTIONS}")
        if aspect not in VALID_ASPECTS:
            raise ValueError(f"Invalid aspect '{aspect}'. Valid: {VALID_ASPECTS}")
        total_count += count
        total_usd += budget.estimate_nano_banana_usd(res, count)

    total_usd = round(total_usd, 4)
    allowed = budget.check_and_confirm_paid_spend(
        est_usd=total_usd,
        item=f"{book} ({len(jobs)} jobs)",
        provider=model_id,
        count=total_count,
        resolution=jobs[0].get("resolution", "2K").upper() if jobs else "2K",
        confirm=confirm,
        dry_run=dry_run,
        max_cost_usd=max_cost,
    )
    if not allowed:
        return 0

    # Load .env and import google.genai ONLY AFTER explicit YES approval
    try:
        from dotenv import load_dotenv
        load_dotenv(REPO_ROOT / ".env")
    except ImportError:
        pass
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise ValueError("Missing GEMINI_API_KEY in OS env or .env")

    from PIL import Image
    from google import genai  # deferred import for zero-cost dry-runs
    from google.genai import types

    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta", "timeout": 60_000})
    out_dir = books_root / book / "04_api_generated" / "images"
    out_dir.mkdir(parents=True, exist_ok=True)

    for j_idx, j in enumerate(jobs, start=1):
        prompt = j["prompt"]
        res = str(j.get("resolution", "2K")).upper()
        aspect = str(j.get("aspect", "1:1"))
        thinking = str(j.get("thinking_level", "minimal"))
        refs = [Path(r) for r in (j.get("refs") or [])][:14]
        count = int(j.get("count", 1))
        base_out = str(j.get("out") or f"nb3_{j_idx:02d}")

        ref_images = []
        for rp in refs:
            with Image.open(rp) as rim:
                ref_images.append(rim.convert("RGB").copy())
        contents = [*ref_images, prompt] if ref_images else prompt

        cfg = types.GenerateContentConfig(
            response_modalities=["IMAGE"],
            image_config=types.ImageConfig(aspect_ratio=aspect, image_size=res),
            thinking_config=types.ThinkingConfig(thinking_level=thinking.upper()),
        )
        for c_idx in range(count):
            print(f"Calling {model_id} ({res}, {aspect}) for {base_out}...", flush=True)
            try:
                response = client.models.generate_content(
                    model=model_id,
                    contents=contents,
                    config=cfg,
                )
            except Exception as exc:
                raise RuntimeError(budget.redact_secret(str(exc), api_key)) from None
            img_bytes = _extract_image_bytes(response)
            suffix = f"_{c_idx + 1}" if count > 1 else ""
            out_path = out_dir / f"{Path(base_out).stem}{suffix}.png"
            out_path.write_bytes(img_bytes)
            sidecar = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "book": book,
                "model": model_id,
                "aspect": aspect,
                "resolution": res,
                "thinking_level": thinking,
                "refs": [r.name for r in refs],
                "prompt": prompt,
                "output": str(out_path),
            }
            out_path.with_suffix(".json").write_text(json.dumps(sidecar, indent=2), encoding="utf-8")
            budget.log_spend(
                {
                    "book": book,
                    "media_type": "image",
                    "model": model_id,
                    "provider": "gemini_api_paid",
                    "item": out_path.stem,
                    "count": 1,
                    "est_usd": budget.estimate_nano_banana_usd(res, 1),
                    "resolution": res,
                    "aspect": aspect,
                    "outputs": [str(out_path)],
                }
            )
            print(f"Saved: {out_path}", flush=True)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Approval-gated Nano Banana 3 API generator (dry-run default).")
    parser.add_argument("--book", required=True)
    parser.add_argument("--batch", type=Path, default=None, help="JSON array of job dicts")
    parser.add_argument("--prompt", default="")
    parser.add_argument("--out", default="hero_01.png")
    parser.add_argument("--aspect", default="1:1", choices=VALID_ASPECTS)
    parser.add_argument("--resolution", default="2K", choices=VALID_RESOLUTIONS)
    parser.add_argument("--thinking-level", default="minimal", choices=VALID_THINKING)
    parser.add_argument("--model", default=MODEL_ID)
    parser.add_argument("--ref", action="append", default=[], type=Path)
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--max-cost", type=float, default=budget.DEFAULT_MAX_COST_USD)
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.batch:
        jobs = json.loads(args.batch.read_text(encoding="utf-8"))
    else:
        if not args.prompt:
            parser.error("Provide --prompt or --batch jobs.json")
        jobs = [
            {
                "prompt": args.prompt,
                "out": args.out,
                "aspect": args.aspect,
                "resolution": args.resolution,
                "thinking_level": args.thinking_level,
                "refs": [str(p) for p in args.ref],
                "count": args.count,
            }
        ]

    sys.exit(
        _run_jobs(
            jobs,
            book=args.book,
            confirm=args.confirm,
            dry_run=args.dry_run,
            max_cost=args.max_cost,
            model_id=args.model,
        )
    )


if __name__ == "__main__":
    main()
