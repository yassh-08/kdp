# KDP Studio Master Map (`c:\kdp`)

> Keep under 100 lines. Read at session start alongside `memory-bank/active_context.md`.

## Folder Map
- `.agents/rules/` — Always-on rules (`01-budget-guard`, `02-windows-print-pipeline`, `03-prompt-standards`, `04-kdp-compliance-style`)
- `.agents/agents/` — 6 subagents (director, prompt, continuity, print, budget, compliance)
- `.agents/skills/` — 6 workflows (`produce-kdp-book`, `kdp-print-qa`, `line-art-style`, `update-memory`, `geminiignore-finops`, `model-handoff`)
- `memory-bank/` — `active_context.md`, `characters_registry.md`, `api_spend_log.json` (`$10.00` active slice)
- `00_SHARED_ASSETS/` — `fonts/` (SIL OFL/Apache TTFs), `templates/kdp_trims.json`, `characters_library/`, `style_references/` (`.geminiignore`d)
- `01_BOOKS/<SLUG>/` — `00_prompts/` (visible), `01_refs/`, `02_pages_raw/`, `03_final_export/`, `04_api_generated/images/` (ignored)
- `scripts/` — `budget.py`, `colab_router.py`, `generate_refs_api.py`, `kdp_pipeline.py`, `qa_gate.py`, `check_publish_ready.py`
- `pipeline/` — Zero-AGPL core engines (`kdp_specs.py`, `clean_lineart.py`, `build_interior.py`, `qa_audit.py`, `build_cover.py`, `make_aplus.py`)
- `colab/` — Version-controlled `KDP_FLUX3_Server.ipynb`, `requirements-flux.txt`, `versions.md`
- `tests/` — Automated pytest verification (`test_pipeline_synthetic.py`, `test_studio_v2.py`)

## Active Books Tracker
| Slug | Track | Trim / Pages | Lang | Phase | Spend | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `BOOK01_cozy_botanical_nooks` | `coloring_book` | `8.5x8.5` / `104 pp` | `en-US` | Phase 2 locked -> Phase 3 batch ready | `$0.00` | `page_01_s108` anchor locked; `page_02..50` manifest ready |
| `001-ocean-bold-easy` (legacy prototype) | `coloring_book` | `8.5x8.5` / `104 pp` | `en-US` | 5-image smoke test archived | `$0.00` | In `books/` (superseded by richer Cozy style) |

## Quick Commands (PowerShell 5.1)
- Budget status: `c:\kdp\.venv\Scripts\python.exe scripts\budget.py --summary`
- Colab health: `c:\kdp\.venv\Scripts\python.exe scripts\colab_router.py --check --type image`
- Trim/spine calc: `c:\kdp\.venv\Scripts\python.exe scripts\kdp_pipeline.py calc --trim 8.5x8.5 --pages 104 --paper white`
- QA gate: `c:\kdp\.venv\Scripts\python.exe scripts\qa_gate.py --book BOOK01_cozy_botanical_nooks --track coloring_book`
- Publish gate: `c:\kdp\.venv\Scripts\python.exe scripts\check_publish_ready.py --book BOOK01_cozy_botanical_nooks`
- Tests: `c:\kdp\.venv\Scripts\python.exe -m pytest -v`
