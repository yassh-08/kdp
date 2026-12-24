---
name: produce-kdp-book
description: >-
  End-to-end Phases 0-6 orchestrator for producing print-ready Amazon KDP Coloring Books
  and Children's Storybooks using FLUX 3 Image Klein (Colab A100) and Nano Banana 3.
  Use when starting a new book, advancing phases, or preparing a release pack.
---

# Produce KDP Book (Phases 0–6 Orchestrator)

1. **Phase 0 — Engine Selector Gate:** Present the engine recommendation table from `.agents/rules/03-prompt-standards.md` and **STOP** for explicit user approval.
2. **Phase 1 — Spec & Prompt Pack:** Run `c:\kdp\.venv\Scripts\python.exe scripts\kdp_pipeline.py scaffold ...` and write `00_prompts/book_spec.json`, `00_prompts/prompt_pack.md`, `00_prompts/batch_manifest.json` (`export-batch`), and `00_prompts/continuity_audit.md`.
3. **Phase 2 — Master & Style Lock:** Generate **2 seeds (`42`, `108`)** of `page_01` (and character masters for storybooks) via `scripts/colab_router.py` (Mode A) or Free AI Studio UI (`01_refs/`). Visually pick winner and save style anchor to `00_SHARED_ASSETS/style_references/`.
4. **Phase 3 — Full Batch Generation:** Run **Mode B Direct Drive-Batch** inside `colab/KDP_FLUX3_Server.ipynb` on Colab Pro A100 (resumable, zero tunnel drops, auto-shutdown ON). Review outputs visually and copy selected winners to `02_pages_raw/`.
5. **Phase 4 — Print Assembly & Blocking QA:** Run `scripts/kdp_pipeline.py build-interior`, `build-cover`, and `scripts/qa_gate.py`. Inspect `03_final_export/qa_previews/` and flip `"human_approved": true` ONLY after real visual inspection.
6. **Phase 5 — Compliance Gate:** Complete `03_final_export/publish_checklist.json` (manual USPTO/EUIPO search, AI disclosure, licenses, metadata) and run `scripts/check_publish_ready.py --book <SLUG>`. Upload manually on `kdp.amazon.com`.
7. **Phase 6 — Memory Refresh:** Run the `update-memory` skill to update `KDP_MAP.md`, `memory-bank/active_context.md`, and `memory-bank/characters_registry.md`.
