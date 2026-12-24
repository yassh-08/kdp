# Amazon KDP Studio (`c:\kdp`) — Master Agent Instructions (v2.1 Blueprint)

Windows 11 PowerShell 5.1 + isolated Python 3.14 (`c:\kdp\.venv\Scripts\python.exe`) + Google Drive Bridge + Colab Pro A100 (**FLUX 3 Image Klein**) + **Nano Banana 3** (Free AI Studio UI first / gated API fallback).
Supported Tracks: **`coloring_book`** (B&W 600 DPI 1-bit interior + full-color cover) & **`childrens_storybook`** (full-color 300+ DPI interior + local vector typesetting).

## Token-Saving Startup Protocol (Mandatory)
1. **NEVER scan the entire `01_BOOKS/` directory tree.**
2. At session start, read **ONLY** `KDP_MAP.md` and `memory-bank/active_context.md`.
3. Read `memory-bank/characters_registry.md` **ONLY** when reusing a recurring character or series style.
4. Read a specific book's `00_prompts/prompt_pack.md` **ONLY** when actively working on that book.

## Non-Negotiable Invariants
1. **Default Spend is `$0.00`:** Prioritize FLUX 3 Image Klein on Colab Pro A100 (`$0` API) and Free Google AI Studio UI (`01_refs/`). Any paid Gemini API call MUST pass `scripts/budget.py` (`--dry-run` default -> `--max-cost` -> `$10.00` slice -> `--confirm` -> typed `YES`).
2. **Windows PowerShell 5.1 Compatibility:** Never use bash-only flags or `&&`/`||` chains in user commands or scripts. Always run Python via `c:\kdp\.venv\Scripts\python.exe` (system Python is 3.15).
3. **Zero-AGPL Stack:** Never install or import `PyMuPDF` (`fitz`, AGPLv3) or `pypotrace` (GPLv2). Use only `pikepdf`, `pypdfium2`, `img2pdf`, `reportlab`, `vtracer`, `resvg`, `opencv-python-headless`, `scikit-image`, `Pillow`, `numpy`, `ImageHash`.
4. **100% Manual KDP Uploads & Zero Amazon Scraping:** NEVER automate `kdp.amazon.com`, NEVER point Playwright/browser bots at Amazon, and NEVER copy competitor characters, titles, or covers.
5. **Mandatory AI Disclosure & Human Approval:** Every book using Nano Banana / FLUX MUST declare **AI-generated images = YES** on KDP. `scripts/qa_gate.py` writes `"human_approved": null` (never auto-approves). `scripts/check_publish_ready.py` blocks publishing until `qa_gate PASS` + `"human_approved": true`.
6. **1-Bit Coloring Interior Integrity:** Never place 1-bit coloring pages with ReportLab (inflates to 8-bit RGB). Use `img2pdf` + `pikepdf` for coloring art pages; use ReportLab ONLY for front matter, storybook vector text overlays, and covers with embedded TTF fonts (`initialFontName`).
7. **Secrets Hygiene:** `.env` is gitignored & `.geminiignore`d. Never print, log, or commit `GEMINI_API_KEY`, `COLAB_API_TOKEN`, or `HF_TOKEN`.

## Specialist Delegation Map
- Concepts, niches, outlines, storyboards → `.agents/agents/book-director.md`
- FLUX 3 `pup` & Nano Banana 3 prompts → `.agents/agents/prompt-director.md`
- Character & series style continuity → `.agents/agents/continuity-bible-keeper.md`
- Trim, bleed, spine, PDF assembly → `.agents/agents/print-layout-engineer.md`
- Cost quotes & Zero-Waste routing → `.agents/agents/budget-auditor.md`
- AI disclosure, licenses, trademarks → `.agents/agents/kdp-compliance-auditor.md`
