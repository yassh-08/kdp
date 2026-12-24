---
name: line-art-style
description: >-
  Prompt engineering rules and Gate 2 human visual QA checklist for creating clean,
  print-ready black-and-white coloring book line art (Bold & Easy, Large Print, Botanical).
  Use when generating prompts, reviewing drafts, or logging review.csv decisions.
---

# Line-Art Style & Gate 2 Review Guide

## Prompt Formula (Bold & Easy / Large Print / Clean B&W)

Always build prompts from this invariant structure so `clean_lineart.py` produces razor-sharp 600 DPI 1-bit output with `0%` gray:

```text
Black and white coloring book page, [style: bold and easy / large print / clean botanical] style.
One [primary subject] with [2-4 simple supporting elements], [viewpoint, e.g., front view],
centered with generous pure white margin around the entire subject.
Uniform thick solid black outlines, all shapes cleanly closed, large open white areas to color.
Pure white background (#FFFFFF).
No shading, no gray tones, no gradients, no hatching, no solid black filled areas,
no text, no letters, no numbers, no borders, no frames, no signatures, no watermarks.
```

### Style Modifiers by Niche
- **Ocean Life (Bold & Easy):** `cute simplified shapes, friendly proportions, thick uniform 4-5 pt black outlines, sparse bubbles and smooth corals, plenty of white space.`
- **Large-Print Flowers (Seniors / Easy):** `large single focal bloom with bold petals, crisp simple leaves, clean rounded stems, zero tiny filigree, high contrast.`
- **Construction Vehicles (Kids):** `generic unbranded cartoon-realistic excavator/dump truck/bulldozer, zero logos, zero brand names, zero letters, chunky wheels and clear mechanical parts.`
- **Botanical / Cottagecore:** `clean continuous ink contours, moderate detail without micro-clutter, botanical balance, crisp closed leaf and petal edges.`

## Aspect Ratios by Trim Size
- For **`8.5" × 11"`** (art safe box `7.5" × 10.0"`): request **`3:4`** aspect ratio (e.g., `896×1152` on FLUX or `3:4` on Nano Banana).
- For **`8.5" × 8.5"`** (art safe box `7.5" × 7.5"`): request **`1:1`** aspect ratio (e.g., `1024×1024`).

## Human Gate 2 Visual Review Checklist (Inspect at 100% Zoom)

Before moving any image from `1-drafts/` to `2-keepers/`, inspect every page at **100% zoom**:

1. **Anatomy & Structure:** Count limbs, fingers, eyes, fins, wings, petals, wheels, and tracks. Reject fused joints, floating limbs, or impossible geometry.
2. **Zero Stray Text:** Reject any letters, pseudo-letters, numbers, signage text, or artist signatures. Add intentional words later with a real embedded font.
3. **Colorability:** Verify shapes are cleanly closed, no huge solid black blobs, no murky gray hatching, and no microscopic slivers too tiny for a pencil or marker.
4. **IP & Lookalike Safety:** Reject any character, logo, or layout resembling Disney, Sanrio, Pokémon, Squishmallows, real vehicle brands, or Coco Wyo covers. Run reverse image search on the cover and hero designs.
5. **Corner Watermarks / Artifacts:** Check all 4 corners carefully for subtle sparkles, borders, or vignette dots. If a corner sparkle appears outside the subject, crop cleanly with `--crop-watermark-margin` rather than letting it print.
6. **Mandatory License Audit Log (`review.csv`):** Record every candidate decision for FLUX Kommunity License v1.0 Section 2.e compliance:
   `file,model,prompt,seed,decision,reason`
