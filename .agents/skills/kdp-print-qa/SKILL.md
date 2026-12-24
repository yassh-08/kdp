---
name: kdp-print-qa
description: >-
  Exact Windows CLI commands for running the zero-AGPL Python 3.14 KDP coloring book
  pipeline (clean_lineart, build_interior, qa_audit, build_cover, make_aplus) and
  troubleshooting QA failures. Use when processing artwork, building PDFs, or auditing files.
---

# KDP Print Pipeline & QA Runbook

Always invoke scripts with the isolated Python 3.14 environment:
`c:\kdp\.venv\Scripts\python.exe`

## Standard Pipeline Commands

### 1. Clean, Binarize, Vectorize (`vtracer` → `resvg`) & Frame to 600 DPI 1-Bit
```powershell
c:\kdp\.venv\Scripts\python.exe pipeline\clean_lineart.py `
  --input books\<slug>\2-keepers `
  --output books\<slug>\3-clean `
  --trim 8.5x11 `
  --dpi 600 `
  --threshold-mode otsu `
  --despeckle-sqmm 0.05 `
  --save-svg
```
- Use `--threshold-mode sauvola` if AI drafts have uneven paper vignetting or shaded backgrounds.
- Use `--thicken-px 1` or `--thicken-px 2` if lines fail the `>= 0.75 pt` stroke width check.
- Use `--no-vectorize` to compare pure Lanczos upscale vs. `vtracer + resvg` vectorization.
- Use `--crop-watermark-margin 0.04` (4% edge trim) if a generator leaves faint corner sparkles.

### 2. Build Lossless 1-Bit Interior PDF (`img2pdf` + `pikepdf` + Embedded TTF Front Matter)
```powershell
c:\kdp\.venv\Scripts\python.exe pipeline\build_interior.py `
  --clean-dir books\<slug>\3-clean `
  --output books\<slug>\out\interior.pdf `
  --trim 8.5x11 `
  --title "Your Exact Title" `
  --subtitle "Your Exact Subtitle" `
  --author "Your Pen Name" `
  --dpi 600
```
Prints exact page count, spine width, full cover dimensions, file size, and US \$9.99 net royalty estimate.

### 3. Run Automated Zero-AGPL QA Preflight Audit
```powershell
c:\kdp\.venv\Scripts\python.exe pipeline\qa_audit.py `
  --pdf books\<slug>\out\interior.pdf `
  --trim 8.5x11 `
  --out-dir books\<slug>\4-qa
```
- Add `--smoke-test` when testing fewer than 24 pages (still logs page-count rule as a violation).
- Outputs `4-qa\qa_report.json` and `4-qa\contact_sheet.html`. Exit code `0` = `QA PASS`.

### 4. Build Full-Wrap Cover PDF (and Optional Ghostscript CMYK PDF/X-1a)
```powershell
c:\kdp\.venv\Scripts\python.exe pipeline\build_cover.py `
  --trim 8.5x11 `
  --pages 104 `
  --front-image books\<slug>\3-clean\001.png `
  --samples books\<slug>\3-clean\002.png books\<slug>\3-clean\003.png books\<slug>\3-clean\004.png books\<slug>\3-clean\005.png `
  --title "Your Exact Title" `
  --subtitle "Your Exact Subtitle" `
  --author "Your Pen Name" `
  --output books\<slug>\out\cover.pdf `
  --pdfx
```

### 5. Generate Amazon A+ Content Modules (`970 × 600 px`, RGB PNG, `< 2 MB`)
```powershell
c:\kdp\.venv\Scripts\python.exe pipeline\make_aplus.py `
  --clean-dir books\<slug>\3-clean `
  --output-dir books\<slug>\out\aplus `
  --title "Your Exact Title"
```

## Troubleshooting QA Failures

| QA Check | Cause | Fix |
| :--- | :--- | :--- |
| `stray_gray_pixels > 0%` | Anti-aliased PNG or ReportLab RGB image embedding | Re-run `clean_lineart.py`; verify `build_interior.py` uses `img2pdf`, never ReportLab for art pages. |
| `min_line_width_pt < 0.75` | Delicate/thin AI strokes | Re-run `clean_lineart.py` with `--thicken-px 1` or `2` (or adjust prompts for bolder outlines). |
| `margin_violation` | Ink inside `0.375"` gutter or `0.25"` outside margin | Re-run `clean_lineart.py` (auto-centers inside `0.5"` safe frame) or inspect `--crop-watermark-margin`. |
| `unembedded_font` | ReportLab created default Helvetica `/F1` | Ensure `initialFontName` is passed with a registered TTF font on every `Canvas`. |
| `effective_dpi < 300` | Low-res raster placed without vectorizing | Enable `--vectorize` (default) at `--dpi 600` in `clean_lineart.py`. |
| `near_duplicate` | Two art pages have `phash` Hamming distance ≤ 20 | Replace the weaker duplicate page in `2-keepers/` and rebuild. |
| `page_count` | Odd count, `< 24`, or `> 108` | Target 40–52 unique single-sided designs (84–108 total pages including 4-page front matter). |
