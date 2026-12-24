---
name: geminiignore-finops
description: >-
  Verify and tune .geminiignore so heavy images, PDFs, exports, reference screenshots, and
  secrets stay excluded from AI context while 00_prompts/ stays visible.
---

# `.geminiignore` FinOps Guard

1. Check exact folder alignment between `scripts/kdp_pipeline.py` and `.geminiignore`:
   - Excluded: `.env`, `.venv/`, `ref-amzon/`, `00_SHARED_ASSETS/`, `books/*/`, `01_BOOKS/*/01_refs/`, `01_BOOKS/*/02_pages_raw/`, `01_BOOKS/*/03_final_export/`, `01_BOOKS/*/04_api_generated/`, `*.png`, `*.jpg`, `*.pdf`, `*.psd`, `*.svg`, `*.log`.
   - Visible: `01_BOOKS/*/00_prompts/`, `scripts/`, `pipeline/`, `memory-bank/`, `KDP_MAP.md`, `AGENTS.md`.
2. Never add `01_BOOKS/*/00_prompts/` to `.geminiignore`.
3. Remind users NOT to open/drag entire image folders into context.
