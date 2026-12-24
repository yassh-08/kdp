---
trigger: always_on
description: Windows 11 PowerShell 5.1 rules, isolated Python 3.14 venv, Zero-AGPL stack, and exact KDP print/bleed/spine/DPI standards for both tracks.
---

# 02 — Windows 11 Print Pipeline Standards

1. **Shell & Environment:**
   - OS: Windows 11, PowerShell 5.1 compatible commands (NO `&&`, NO `||`, NO bash-only flags).
   - Always invoke Python via **`c:\kdp\.venv\Scripts\python.exe`** (Python 3.14.10; system Python is 3.15).
2. **Zero-AGPL Stack:** NEVER install or import `PyMuPDF` (`fitz`, AGPLv3) or `pypotrace` (GPLv2). Use only `pikepdf`, `pypdfium2`, `img2pdf`, `reportlab`, `vtracer`, `resvg`, `opencv-python-headless`, `scikit-image`, `Pillow`, `numpy`, `ImageHash`.
3. **Locked Workspace Folders (Exact Match with `.geminiignore`):**
   - `01_BOOKS/<SLUG>/00_prompts/` (visible to agents)
   - `01_BOOKS/<SLUG>/01_refs/` (free UI assets, ignored)
   - `01_BOOKS/<SLUG>/02_pages_raw/` (approved pages ready for layout, ignored)
   - `01_BOOKS/<SLUG>/03_final_export/` (interior PDF, cover PDF, `qa_report.json`, `publish_checklist.json`, ignored)
   - `01_BOOKS/<SLUG>/04_api_generated/images/` (Colab FLUX 3 & API outputs + sidecar `.json`, ignored)
4. **Track A — Coloring Books (`coloring_book`):**
   - Standard trims: `8.5" × 8.5"` (square Cozy/Bold & Easy) or `8.5" × 11"`. No bleed inside (`0.5"` safe margins).
   - Single-sided odd (recto) art pages with blank white even (verso) backs (`84–108` total pages; flat `$2.84` US/AU cost up to `108` pp).
   - Pure **1-bit monochrome (`mode="1"`, `0.0%` gray)** at **600 DPI** via `vtracer + resvg`, minimum stroke **`>= 0.75 pt`**.
   - NEVER place 1-bit art with ReportLab — always use **`img2pdf` + `pikepdf`** (lossless CCITT Group 4).
5. **Track B — Children's Storybooks (`childrens_storybook`):**
   - Standard trims: `8.5" × 8.5"`, `8.5" × 11"`, or `11" × 8.5"`. Full-color **`>= 300 DPI`** at trim + bleed (`+0.125"` outer width, `+0.25"` height).
   - Page count: **`24–36` pages** (paperback minimum `24`). **NO spine text under `79` pages** (color-wrapped blank spine).
   - NEVER bake story text into AI illustrations. Reserve negative space and overlay crisp local **vector TTF text** from `00_prompts/story_text.json` inside safe margins (`>= 0.5"` gutter, `>= 0.375"` outer trim).
6. **Full-Wrap Cover Specs (Both Tracks):**
   - Width = `0.125" + trim_w + spine + trim_w + 0.125"`; Height = `trim_h + 0.25"`.
   - Spine multipliers: White/Std Color `0.002252"`, Cream `0.0025"`, Premium Color `0.002347"`.
   - Always embed TTF fonts (`initialFontName` in ReportLab), export CMYK via Ghostscript, and keep lower-right **`2.0" × 1.2"`** back-cover barcode box (`0.25"` inset) completely clear white.
