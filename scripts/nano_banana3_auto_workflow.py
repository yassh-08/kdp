"""Autonomous, resumable Nano Banana 3 story-page generator workflow.

Runs inside Antigravity's `run_workflow` tool:
- Skips any page already saved in c:\\kdp\\nano_banana3\\page_XX.png (> 10 KB)
- Generates ONE clean 1:1 coloring page at a time via `image-generator` ($0.00 API spend)
- On HTTP 503 / UNAVAILABLE / capacity error: backs off politely (60s -> 120s -> 180s -> 240s -> 300s)
  and automatically retries the same page until the server recovers!
- Tracks live state in c:\\kdp\\nano_banana3\\_progress.json
"""

import asyncio
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

MANIFEST_PATH = Path(r"c:\kdp\01_BOOKS\BOOK01_cozy_botanical_nooks\00_prompts\nano_banana3_all_50_prompts.json")
OUT_DIR = Path(r"c:\kdp\nano_banana3")
CHAR_SHEET = OUT_DIR / "00_character_sheet.png"
PROGRESS_PATH = OUT_DIR / "_progress.json"
VENV_PYTHON = r"c:\kdp\.venv\Scripts\python.exe"

BACKOFF_SCHEDULE = [60, 120, 180, 240, 300]
SUCCESS_PAUSE_S = 15
MAX_CONSECUTIVE_503 = 200
NON_503_MAX_ATTEMPTS = 2
MIN_VALID_BYTES = 10_000

RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["ok", "503", "error"]},
        "saved_path": {"type": "string"},
        "note": {"type": "string"},
    },
    "required": ["status"],
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_progress(state: dict) -> None:
    state["updated_at"] = now_iso()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PROGRESS_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


def save_as_rgb_png(src_path: str, dst_path: Path) -> bool:
    if not src_path:
        return False
    src = Path(src_path)
    if not src.exists():
        return False
    subprocess.run(
        [
            VENV_PYTHON,
            "-c",
            "from PIL import Image; import sys; Image.open(sys.argv[1]).convert('RGB').save(sys.argv[2])",
            str(src),
            str(dst_path),
        ],
        check=True,
    )
    return dst_path.exists() and dst_path.stat().st_size > MIN_VALID_BYTES


def is_capacity_error(text: str) -> bool:
    low = (text or "").lower()
    return any(tok in low for tok in ("503", "unavailable", "capacity", "overloaded", "resource_exhausted"))


def build_agent_prompt(item: dict) -> str:
    return (
        f"Generate ONE clean 1:1 square pure black-and-white coloring book page for {item['page_id']} "
        f"({item['title']}) using the character reference sheet at `{CHAR_SHEET}`.\n"
        "STRICT RULES:\n"
        "- Do NOT run any second refinement passes.\n"
        "- If generation succeeds, call finish with "
        '{"status": "ok", "saved_path": "<exact file path>", "note": "generated"}.\n'
        "- If the server returns HTTP 503, UNAVAILABLE, or capacity error, do NOT retry internally — "
        'immediately call finish with {"status": "503", "saved_path": "", "note": "<short error>"}.\n'
        "- On any other error, call finish with "
        '{"status": "error", "saved_path": "", "note": "<short error>"}.\n\n'
        f"Prompt:\n{item['prompt']}"
    )


OUT_DIR.mkdir(parents=True, exist_ok=True)
manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
pages = manifest["pages"]
total_pages = len(pages)

state = {
    "status": "running",
    "total_pages": total_pages,
    "completed_count": 0,
    "current_page": None,
    "last_event": "starting",
    "consecutive_503": 0,
    "completed_pages": [],
    "failed_pages": [],
}

phase("Auto Nano Banana 3 Runner")
log(f"Loaded {total_pages} pages from {MANIFEST_PATH.name}. Output: {OUT_DIR}")

for item in pages:
    page_id = item["page_id"]
    dst = OUT_DIR / item["filename"]
    if dst.exists() and dst.stat().st_size > MIN_VALID_BYTES:
        state["completed_pages"].append(page_id)
        state["completed_count"] = len(state["completed_pages"])
        log(f"SKIP {item['filename']} (already exists, {dst.stat().st_size} bytes)")

state["last_event"] = f"resumed with {state['completed_count']}/{total_pages} already done"
write_progress(state)

consecutive_503 = 0
stopped_for_503 = False

for item in pages:
    page_id = item["page_id"]
    dst = OUT_DIR / item["filename"]
    if dst.exists() and dst.stat().st_size > MIN_VALID_BYTES:
        continue

    state["current_page"] = page_id
    non_503_attempts = 0

    while True:
        state["last_event"] = f"generating {page_id} ({item['title']})"
        state["consecutive_503"] = consecutive_503
        write_progress(state)
        log(f"RUN {page_id} — {item['title']}")

        try:
            res = await agent(
                build_agent_prompt(item),
                schema=RESULT_SCHEMA,
                role=f"Nano {page_id}",
                type_name="image-generator",
            )
        except Exception as exc:
            msg = str(exc)
            if is_capacity_error(msg):
                res = {"status": "503", "saved_path": "", "note": msg[:200]}
            else:
                res = {"status": "error", "saved_path": "", "note": msg[:200]}

        status = res.get("status", "error")
        saved_path = res.get("saved_path", "")
        note = res.get("note", "")

        if status == "ok" and save_as_rgb_png(saved_path, dst):
            consecutive_503 = 0
            if page_id not in state["completed_pages"]:
                state["completed_pages"].append(page_id)
            state["completed_count"] = len(state["completed_pages"])
            state["consecutive_503"] = 0
            state["last_event"] = f"saved {item['filename']} ({state['completed_count']}/{total_pages})"
            write_progress(state)
            log(f"DONE {item['filename']} ({state['completed_count']}/{total_pages})")
            if state["completed_count"] < total_pages:
                await asyncio.sleep(SUCCESS_PAUSE_S)
            break

        if status == "503" or is_capacity_error(note):
            consecutive_503 += 1
            wait_s = BACKOFF_SCHEDULE[min(consecutive_503 - 1, len(BACKOFF_SCHEDULE) - 1)]
            state["consecutive_503"] = consecutive_503
            state["last_event"] = (
                f"503 on {page_id} — waiting {wait_s}s ({consecutive_503}/{MAX_CONSECUTIVE_503})"
            )
            write_progress(state)
            log(state["last_event"])
            if consecutive_503 >= MAX_CONSECUTIVE_503:
                stopped_for_503 = True
                break
            await asyncio.sleep(wait_s)
            continue

        # Non-503 error: allow 1 retry then skip and continue
        non_503_attempts += 1
        err_msg = f"error on {page_id} (attempt {non_503_attempts}/{NON_503_MAX_ATTEMPTS}): {note}"
        log(err_msg)
        state["last_event"] = err_msg
        write_progress(state)
        if non_503_attempts >= NON_503_MAX_ATTEMPTS:
            state["failed_pages"].append({"page_id": page_id, "note": note})
            write_progress(state)
            break
        await asyncio.sleep(20)

    if stopped_for_503:
        log(f"PAUSED after {MAX_CONSECUTIVE_503} consecutive 503 responses. All completed pages saved safely.")
        break

state["current_page"] = None
if stopped_for_503:
    state["status"] = "paused_503"
    state["last_event"] = f"paused after {MAX_CONSECUTIVE_503} consecutive 503s ({state['completed_count']}/{total_pages} done)"
elif state["failed_pages"]:
    state["status"] = "completed_with_errors"
    state["last_event"] = f"done {state['completed_count']}/{total_pages}, failed={len(state['failed_pages'])}"
else:
    state["status"] = "completed"
    state["last_event"] = f"all {total_pages}/{total_pages} pages generated cleanly!"

write_progress(state)
print(json.dumps({
    "status": state["status"],
    "completed_count": state["completed_count"],
    "total_pages": total_pages,
    "failed_pages": state["failed_pages"],
}, indent=2))
