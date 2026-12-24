"""Stdlib-only Windows -> Google Drive -> Colab Pro A100 FLUX 3 bridge client.

Zero external dependencies. Reads GDRIVE_BRIDGE_DIR and COLAB_API_TOKEN from OS env or .env.
NEVER prints or writes COLAB_API_TOKEN to stdout, errors, or sidecar JSON files.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import struct
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import budget  # noqa: E402


def _load_env_file(env_path: Path) -> Dict[str, str]:
    vals: Dict[str, str] = {}
    if not env_path.exists():
        return vals
    for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals


def get_config(repo_root: Path = REPO_ROOT) -> Tuple[Path, str]:
    file_env = _load_env_file(repo_root / ".env")
    bridge = os.environ.get("GDRIVE_BRIDGE_DIR") or file_env.get("GDRIVE_BRIDGE_DIR") or ""
    token = os.environ.get("COLAB_API_TOKEN") or file_env.get("COLAB_API_TOKEN") or ""
    if not bridge:
        raise ValueError("Missing GDRIVE_BRIDGE_DIR in OS env or .env")
    if not token:
        raise ValueError("Missing COLAB_API_TOKEN in OS env or .env")
    return Path(bridge), token


def _discover_base_url(bridge_dir: Path, media_type: str = "image") -> str:
    ep_file = bridge_dir / f"endpoint_{media_type}.json"
    if not ep_file.exists():
        raise FileNotFoundError(
            f"Endpoint file not found: {ep_file}. Start Cell 4 (Mode A) in colab/KDP_FLUX3_Server.ipynb first."
        )
    data = json.loads(ep_file.read_text(encoding="utf-8"))
    url = str(data.get("base_url", "")).rstrip("/")
    if not url:
        raise ValueError(f"endpoint_{media_type}.json is missing 'base_url'.")
    return url


def _http_json(
    url: str,
    token: str,
    method: str = "GET",
    payload: Optional[dict] = None,
    timeout: int = 30,
) -> dict:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    data_bytes = None
    if payload is not None:
        data_bytes = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(budget.redact_secret(f"HTTP {exc.code} on {url}: {body}", token)) from None
    except Exception as exc:
        raise RuntimeError(budget.redact_secret(str(exc), token)) from None


def probe_png_dimensions(png_path: Path) -> Tuple[int, int]:
    """Read PNG width/height directly from IHDR chunk using stdlib only."""
    data = png_path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError(f"Not a valid PNG file: {png_path}")
    width, height = struct.unpack(">II", data[16:24])
    return int(width), int(height)


def wait_for_synced_file(path: Path, timeout_s: int = 60) -> Path:
    deadline = time.time() + timeout_s
    last_sz = -1
    stable = 0
    while time.time() < deadline:
        if path.exists():
            sz = path.stat().st_size
            if sz > 0 and sz == last_sz:
                stable += 1
                if stable >= 2:
                    return path
            else:
                last_sz = sz
                stable = 0
        time.sleep(1.5)
    raise FileNotFoundError(f"Timed out waiting for Drive output to sync ({timeout_s}s): {path}")


def verify_output_sidecar(
    requested_w: int,
    requested_h: int,
    requested_refs: List[str],
    probed_w: int,
    probed_h: int,
    server_status: dict,
) -> List[str]:
    mismatches: List[str] = []
    if probed_w != requested_w or probed_h != requested_h:
        mismatches.append(
            f"dimension_mismatch: requested {requested_w}x{requested_h}, probed {probed_w}x{probed_h}"
        )
    actual_refs = [Path(r).name for r in server_status.get("used_refs", [])]
    exp_refs = [Path(r).name for r in requested_refs]
    if actual_refs != exp_refs:
        mismatches.append(f"used_refs_mismatch: requested {exp_refs}, server used {actual_refs}")
    return mismatches


def submit_and_verify(
    book: str,
    page: str,
    prompt: str,
    width: int = 1024,
    height: int = 1024,
    steps: int = 16,
    seed: int = 42,
    ref_images: Optional[List[Path]] = None,
    confirm: bool = False,
    bridge_dir: Optional[Path] = None,
    token: Optional[str] = None,
    books_root: Path = REPO_ROOT / "01_BOOKS",
    ledger_path: Path = budget.DEFAULT_LEDGER_PATH,
    poll_interval_s: float = 2.0,
    timeout_s: int = 1800,
) -> Tuple[int, dict]:
    refs = list(ref_images or [])
    ref_names = [p.name for p in refs]
    w = max(256, (int(width) // 16) * 16)
    h = max(256, (int(height) // 16) * 16)
    clamped_steps = max(4, min(16, int(steps)))
    out_filename = f"{page}_s{seed}.png"
    dest_dir = books_root / book / "04_api_generated" / "images"
    dest_png = dest_dir / out_filename
    dest_sidecar = dest_png.with_suffix(".json")

    if not confirm:
        print(f"DRY-RUN colab_router | book={book} | page={page} | {w}x{h} | steps={clamped_steps} | seed={seed}")
        print(f"  refs={ref_names} | est_usd=$0.00 | est_colab_cu=~0.02-0.08")
        print(f"  output={dest_png}")
        print("DRY-RUN: Re-run with --confirm to submit to Colab Pro A100.")
        return 0, {"dry_run": True, "output": str(dest_png)}

    if bridge_dir is None or token is None:
        bridge_dir, token = get_config()

    base_url = _discover_base_url(bridge_dir, "image")
    inputs_dir = bridge_dir / "inputs"
    inputs_dir.mkdir(parents=True, exist_ok=True)
    for rp in refs:
        if not rp.exists():
            raise FileNotFoundError(f"Reference image does not exist locally: {rp}")
        shutil.copy2(rp, inputs_dir / rp.name)

    sub = _http_json(
        f"{base_url}/submit",
        token=token,
        method="POST",
        payload={
            "prompt": prompt,
            "output_filename": out_filename,
            "width": w,
            "height": h,
            "steps": clamped_steps,
            "seed": seed,
            "ref_images": ref_names,
        },
    )
    job_id = sub["job_id"]
    deadline = time.time() + timeout_s
    status_data: dict = {}
    while time.time() < deadline:
        status_data = _http_json(f"{base_url}/status/{job_id}", token=token, method="GET")
        st = status_data.get("status")
        if st == "completed":
            break
        if st == "failed":
            raise RuntimeError(budget.redact_secret(f"Colab job {job_id} failed: {status_data.get('error')}", token))
        time.sleep(poll_interval_s)
    else:
        raise TimeoutError(f"Colab job {job_id} timed out after {timeout_s}s")

    drive_out = bridge_dir / "outputs" / "images" / out_filename
    wait_for_synced_file(drive_out, timeout_s=60)
    dest_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(drive_out, dest_png)

    probed_w, probed_h = probe_png_dimensions(dest_png)
    mismatches = verify_output_sidecar(w, h, ref_names, probed_w, probed_h, status_data)
    verification_passed = len(mismatches) == 0

    redacted_cmd = budget.redact_secret(
        f"colab_router.py --book {book} --page {page} --seed {seed} --steps {clamped_steps} --width {w} --height {h} --confirm",
        token,
    )
    sidecar = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "command": redacted_cmd,
        "book": book,
        "page": page,
        "job_id": job_id,
        "requested": {
            "width": w,
            "height": h,
            "steps": clamped_steps,
            "seed": seed,
            "ref_images": ref_names,
            "prompt": budget.redact_secret(prompt, token),
        },
        "actual": {
            "width": probed_w,
            "height": probed_h,
            "used_refs": status_data.get("used_refs", []),
            "final_caption": budget.redact_secret(str(status_data.get("final_caption", "")), token),
            "server_status": status_data.get("status"),
        },
        "verification_passed": verification_passed,
        "mismatches": mismatches,
    }
    dest_sidecar.write_text(json.dumps(sidecar, indent=2), encoding="utf-8")

    budget.log_spend(
        {
            "book": book,
            "media_type": "image",
            "model": "flux3-image-klein-colab-a100",
            "provider": "colab_pro_gdrive_bridge_a100",
            "item": f"{page}_s{seed}",
            "count": 1,
            "est_usd": 0.0,
            "est_colab_cu": "~0.02-0.08",
            "resolution": f"{probed_w}x{probed_h}",
            "steps": clamped_steps,
            "seed": seed,
            "job_id": job_id,
            "outputs": [str(dest_png)],
            "verification_passed": verification_passed,
        },
        ledger_path=ledger_path,
    )

    if not verification_passed:
        print(f"VERIFICATION FAILED (HARD STOP): {mismatches}", file=sys.stderr)
        return 1, sidecar

    print(f"OK: {dest_png} ({probed_w}x{probed_h}) | sidecar: {dest_sidecar}")
    print("REMINDER: Shut down Colab A100 when done -> python scripts\\colab_router.py --shutdown --type image")
    return 0, sidecar


def main() -> None:
    parser = argparse.ArgumentParser(description="Windows -> Google Drive -> Colab Pro A100 FLUX 3 router.")
    parser.add_argument("--type", default="image", choices=["image"])
    parser.add_argument("--check", action="store_true", help="GET /health")
    parser.add_argument("--shutdown", action="store_true", help="POST /shutdown to unassign A100")
    parser.add_argument("--book", "--episode", dest="book", default="")
    parser.add_argument("--page", "--clip", dest="page", default="page_01")
    parser.add_argument("--prompt", default="")
    parser.add_argument("--width", type=int, default=1024)
    parser.add_argument("--height", type=int, default=1024)
    parser.add_argument("--steps", type=int, default=16)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--ref-image", action="append", default=[], type=Path)
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args()

    if args.check:
        bridge_dir, token = get_config()
        base_url = _discover_base_url(bridge_dir, args.type)
        res = _http_json(f"{base_url}/health", token=token, method="GET")
        print(budget.redact_secret(json.dumps(res, indent=2), token))
        sys.exit(0)

    if args.shutdown:
        bridge_dir, token = get_config()
        base_url = _discover_base_url(bridge_dir, args.type)
        res = _http_json(f"{base_url}/shutdown", token=token, method="POST")
        print(budget.redact_secret(json.dumps(res, indent=2), token))
        sys.exit(0)

    if not args.book or not args.prompt:
        parser.error("--book and --prompt are required for generation (or use --check / --shutdown).")

    code, _ = submit_and_verify(
        book=args.book,
        page=args.page,
        prompt=args.prompt,
        width=args.width,
        height=args.height,
        steps=args.steps,
        seed=args.seed,
        ref_images=args.ref_image,
        confirm=args.confirm,
    )
    sys.exit(code)


if __name__ == "__main__":
    main()
