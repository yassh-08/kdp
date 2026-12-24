# Amazon KDP Pre-Publish Compliance Checklist (Manual Human Gate)

Run `scripts/qa_gate.py` and `scripts/check_publish_ready.py` before uploading manually on `kdp.amazon.com`.

## 1. Account, Tax & Weekly Cap (Morocco)
- [ ] Form **W-8BEN** complete with 8-digit Moroccan **Identifiant Fiscal (IF)** — Tax Profile shows **10%** US withholding (not 30%).
- [ ] Payout account verified (MAD wire `$100` min/marketplace or KDP-participating PSP with 45-day KYC).
- [ ] Under weekly cap: max **2 new titles created** and **2 submitted per format per week** (resets Sunday 00:00 UTC).
- [ ] One KDP account only; **100% manual browser upload** (zero bots/scrapers).

## 2. AI Disclosure, Licenses & IP Safety
- [ ] **AI-Generated Images = YES** selected in KDP Content Details (mandatory even after vectorization/cleanup).
- [ ] Commercial license verified: FLUX Kommunity License v1.0 (`<$5M/yr` revenue + human output review logged) / Gemini Terms / SIL OFL or Apache fonts.
- [ ] Manual USPTO TESS & EUIPO trademark search cleared for Title, Subtitle, Author/Pen Name, and all 7 backend keywords.
- [ ] Zero third-party IP, lookalike characters, or competitor brand names (no Coco Wyo, Amelia Green, Disney, Sanrio, Pokémon, real vehicle brands).

## 3. Metadata (Locks Permanently 72 Hours Post-Publish)
- [ ] Title + Subtitle combined **`< 200` characters** and matches front cover **verbatim**.
- [ ] Author/Pen Name non-deceptive and matches cover verbatim.
- [ ] **Low-Content checkbox UNCHECKED** (for unique coloring books / storybooks) → Free KDP ISBN selected.
- [ ] **7 backend keywords**: accurate phrases, zero repetition from title/category, zero brands, quotes, `"bestselling"`, `"free"`, `"new"`, or Amazon program names.
- [ ] **Book Description**: basic HTML only (`<p>`, `<br>`, `<b>`, `<i>`, `<ul>`, `<h4>`-`<h6>`); zero emojis, URLs, emails, prices, reviews, or review requests.
- [ ] **Reading Age & Grade Range** set (mandatory for Children's Storybooks).

## 4. Print Quality & Pricing (`03_final_export/`)
- [ ] `qa_gate.py` prints **PASS** AND `"human_approved": true` flipped manually in `qa_report.json` after visual inspection.
- [ ] Coloring books: even **80–108 pp** (flat `$2.84` US/AU cost), single-sided recto art + blank white versos, pure 1-bit `0.0%` gray, line width `>= 0.75 pt`, effective DPI `>= 300` (target `600`), gutter margin `>= 0.5"`.
- [ ] Storybooks: **24–36 pp**, full-color `>= 300` DPI, vector text inside safe margins (`>= 0.5"` gutter, `>= 0.375"` outer), **blank spine under 79 pages**.
- [ ] Full-wrap cover: exact KDP dimensions, CMYK, embedded fonts, clear **`2.0" × 1.2"`** barcode zone (bottom-right of back cover, `0.25"` inset), mixed color + B&W preview thumbnails recommended on back cover.
- [ ] List price **`>= $9.99` USD** (`€9.99` / `£7.99` / `CA$13.99` / `AU$13.99`) to unlock the **60% royalty cliff**.
- [ ] Inspected every spread inside **KDP Print Previewer** before clicking Publish (expect **3–4 week** review lead time for coloring/activity books).
