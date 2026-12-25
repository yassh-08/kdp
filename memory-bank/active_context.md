# Active Context — Amazon KDP Studio

- **Last Updated:** 2026-12-24
- **Active Book:** `BOOK01_cozy_botanical_nooks` (`coloring_book`, `8.5" × 8.5"`, No Bleed, `104 pp`, `en-US`, `$9.99`)
- **Series:** Cozy Botanical & Cottagecore Series (Book 1)
- **Current Phase:** **Phase 2 Style Lock COMPLETE** (`page_01_s108` locked at `00_SHARED_ASSETS/style_references/cozy_botanical_anchor.png`; cleaned 600 DPI 1-bit smoke test verified; `prompt_pack.md` + `batch_manifest.json` updated with clean-surface guard & style-anchor ref for `page_02`–`page_50`)
- **Paid API Spend (Active `$10.00` Slice):** **`$0.00`**
- **Colab GPU Status:** Offline (shut down after every run!)
- **Single Next Step:** Upload `cozy_botanical_anchor.png` into `MyDrive/KDP_Bridge/inputs/` and the updated `batch_manifest.json` into `MyDrive/KDP_Bridge/`, then run **Cell 5 (Mode B)** in `colab/KDP_FLUX3_Server.ipynb` with `MAX_JOBS = None` to generate `page_02`–`page_50` on A100.
