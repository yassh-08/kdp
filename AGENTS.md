# KDP Coloring Book Studio (`c:\kdp`)

Morocco-based, zero-extra-API-cost Amazon KDP coloring book publishing studio running on Windows 11 with isolated Python 3.14 (`c:\kdp\.venv\Scripts\python.exe`).

## Non-Negotiable Invariants

1. **Zero Paid API Usage:** Do NOT use paid `GEMINI_API_KEY` billing or create paid image API scripts. Generate artwork via:
   - Antigravity's built-in `image-generator` subagent (Nano Banana, covered by Google AI Pro Student quota),
   - Google Colab **A100** running FLUX 3 Image Klein (`colab/flux3_klein_batch.ipynb`), or
   - Manual downloads from Gemini Web App / Google Flow placed in `books/<slug>/1-drafts/`.
2. **Zero-AGPL Python Stack:** Never install or import `PyMuPDF` (`fitz`, AGPLv3) or `pypotrace` (GPLv2). Use only the permissive stack in `requirements.txt` (`pikepdf`, `pypdfium2`, `img2pdf`, `reportlab`, `vtracer`, `resvg`, `opencv-python-headless`, `scikit-image`, `Pillow`, `numpy`, `ImageHash`).
3. **100% Manual KDP Uploads & Zero Scraping:** NEVER automate KDP Bookshelf uploads, NEVER point browser/Playwright tools at `kdp.amazon.com`, and NEVER build scrapers for Amazon.com. Keep all niche checks manual in a browser.
4. **Always Use the Isolated Python 3.14 Venv:** Run all pipeline scripts and tests via `c:\kdp\.venv\Scripts\python.exe` (system Python is 3.15).
5. **Mandatory Human Gates & Automated QA:**
   - **Gate 1 (Niche & Prompts):** User approves `brief.md`, `prompts.csv`, and trademark search before batch generation.
   - **Gate 2 (Visual QA):** User inspects candidate artwork at 100% zoom and logs decisions in `review.csv` (anatomy, garbled text, IP lookalikes, closed shapes).
   - **Gate 3 (Pre-Upload):** `pipeline/qa_audit.py` MUST print `QA PASS`, and user manually verifies spreads in KDP Print Previewer before clicking Publish.
6. **1-Bit Interior Integrity:** Never place 1-bit coloring pages with ReportLab (it inflates them to 8-bit RGB). Use `img2pdf` + `pikepdf` for interior art pages; use ReportLab ONLY for text front matter and covers with explicitly embedded TTF fonts (`initialFontName`).

## Workspace Layout

- `.agents/rules/kdp-compliance.md` — Verified December 2026 KDP policy, tax, and print rules.
- `.agents/skills/line-art-style/SKILL.md` — Line-art prompt standards and Gate 2 review checklist.
- `.agents/skills/kdp-print-qa/SKILL.md` — Exact pipeline CLI commands and QA troubleshooting.
- `pipeline/` — Deterministic Python 3.14 modules (`kdp_specs.py`, `clean_lineart.py`, `build_interior.py`, `qa_audit.py`, `build_cover.py`, `make_aplus.py`).
- `colab/flux3_klein_batch.ipynb` — Google Colab A100 batch notebook for FLUX 3 Image Klein.
- `books/<slug>/` — Per-book workspace (`1-drafts/`, `2-keepers/`, `3-clean/`, `4-qa/`, `out/`).
