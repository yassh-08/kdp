---
trigger: always_on
description: Phase 0 Smart Engine Selector, verified FLUX 3 pup prompt rules, Nano Banana 3 prompt rules, and 2-seed style calibration.
---

# 03 — Engine Selection & Prompt Standards

## Phase 0 — Smart Engine Selector (STOP for User Approval Before Generating)
| KDP Asset Type | Default Engine (`$0` API First) | Escalation / Fallback |
| :--- | :--- | :--- |
| Coloring Book Style Anchor & Line-Art Pages (30–50 pp) | **FLUX 3 Image Klein (Colab A100, Mode B Drive-Batch)** | Nano Banana 3 (Free UI) |
| Storybook Character Masters & Style Anchor | **FLUX 3 Image Klein (Colab A100, Mode A)** | Nano Banana 3 (Free UI) |
| Storybook Interior Pages (24–36 text-free spreads) | **FLUX 3 Image Klein (Colab A100, Mode B Drive-Batch)** | Paid Nano Banana 3 (hero only) |
| Front/Back Covers & Title Typography | **Nano Banana 3 (Free AI Studio UI -> `01_refs/`)** | Paid Nano Banana 3 (`2K`/`4K`, gated) |
| Amazon A+ Content Banners | **Nano Banana 3 (Free AI Studio UI -> `01_refs/`)** | Paid Nano Banana 3 (`2K`/`4K`, gated) |

## Verified FLUX 3 Image Klein (`pup`) Prompt Rules
- Pinned repo: `black-forest-labs/flux-3-image-klein` @ `3b767ff9b5261d71645e2ec49d87d298d955238d` (steps `4–16`, default `16`; width/height **multiples of 16**).
- `ModularPipeline` **always runs `pup` (Prompt Upsampler)** returning expanded prose referencing `"the first image"`, `"the second image"`, etc.
- Write clear **natural-language prose** referencing `"the first image"`, `"the second image"`. **NEVER** pass raw `[y_min, x_min, y_max, x_max]` bracket arrays or `<ref_image_0>` tags.
- Because `pup` downscales refs (`~512×512`) with 3+ refs, **repeat locked style traits, line weight, border style, character features, wardrobe, palette, and key props verbatim in words** inside every prompt.
- **Anti-clipping phrasing:** When combining a character master with a background/room reference, NEVER write `"inside the exact ... Preserve the [objects]..."` — frame the subject naturally in the foreground matching the reference's lighting and decor.
- **Phase 2 Calibration:** Always generate **2 seeds (`42` and `108`)** of a hero/sample page and get human visual sign-off before running full 24–50+ page batches.

## Nano Banana 3 Prompt Rules
- Free Google AI Studio UI first (`01_refs/`); paid API fallback only via `scripts/generate_refs_api.py` (supports 0–14 refs, `1K`/`2K`/`4K`/`8K`, aspects `1:1`, `2:3`, `3:4`, `4:5`, `16:9`, `9:16`).
- Always specify clean background zones where title typography (covers) or story text (storybooks) will sit, with ZERO accidental gibberish text baked into interior pages.
