---
name: kdp-print-qa
description: >-
  Exact Windows 11 PowerShell 5.1 CLI commands for running the zero-AGPL KDP print pipeline
  (kdp_pipeline.py, qa_gate.py, check_publish_ready.py, clean_lineart.py, build_cover.py,
  make_aplus.py) across both Coloring Books and Children's Storybooks.
---

# KDP Print Pipeline & QA Runbook (PowerShell 5.1)

Always invoke with isolated Python 3.14: `c:\kdp\.venv\Scripts\python.exe` (NO `&&`/`||`).

## Core Commands
- **Calculate Trim / Bleed / Spine:**
  `c:\kdp\.venv\Scripts\python.exe scripts\kdp_pipeline.py calc --trim 8.5x8.5 --pages 104 --paper white`
- **Export Colab Mode B Drive-Batch Manifest:**
  `c:\kdp\.venv\Scripts\python.exe scripts\kdp_pipeline.py export-batch --book BOOK01_cozy_botanical_nooks`
- **Build Interior PDF (Coloring Book 600 DPI 1-bit OR Storybook Vector Text):**
  `c:\kdp\.venv\Scripts\python.exe scripts\kdp_pipeline.py build-interior --book <SLUG> --track coloring_book`
- **Build Full-Wrap Bubbly CMYK Cover PDF:**
  `c:\kdp\.venv\Scripts\python.exe scripts\kdp_pipeline.py build-cover --book <SLUG> --front-image <path> --color-samples <imgs...> --samples <bw_imgs...>`
- **Run Blocking Local QA Gate (`$0`, writes `"human_approved": null`):**
  `c:\kdp\.venv\Scripts\python.exe scripts\qa_gate.py --book <SLUG> --track coloring_book`
- **Run Blocking KDP Pre-Publish Validator:**
  `c:\kdp\.venv\Scripts\python.exe scripts\check_publish_ready.py --book <SLUG>`

## Troubleshooting QA Failures
- `stray_gray_pixels > 0%`: Re-run `pipeline/clean_lineart.py` (strict 1-bit `mode="1"`); never place B&W art with ReportLab.
- `min_line_width_pt < 0.75`: Re-run `clean_lineart.py --thicken-px 1` (or `2`).
- `margin_violation`: Check `0.5"` gutter & `0.25"`/`0.375"` outer safe margins; verify `story_text.json` coordinates for storybooks.
- `unembedded_font`: Ensure ReportLab uses `initialFontName` with a registered static TTF from `00_SHARED_ASSETS/fonts/` or `C:\Windows\Fonts\`.
- `spine_text_forbidden`: Leave spine blank whenever `page_count < 79`.
- `human_approved`: Open `03_final_export/qa_previews/`, inspect every page, then manually set `"human_approved": true` in `03_final_export/qa_report.json`.
