---
trigger: always_on
description: Strict $0.00 default spend guard, $10 credit slice cap, dry-run -> confirm -> typed YES gate, and Colab A100 CU shutdown protection.
---

# 01 — Budget Guard & Colab CU Protection

1. **Default Spend is `$0.00`:** Always use **FLUX 3 Image Klein on Colab Pro A100** (`$0.00` GCP API) and **Free Google AI Studio UI** (`01_refs/`) before considering paid Gemini API calls.
2. **Active Credit Slice:** Protect the `$100` Google Cloud / Gemini API credit pool using an active **`$10.00` slice** tracked in `memory-bank/api_spend_log.json`. Hard default per-run cap: **`$2.00`**.
3. **Single Source of Truth (`scripts/budget.py`):** Verified Nano Banana 3 per-image pricing (`2026-12-21`):
   - `1K`: `$0.0336` | `2K`: `$0.0504` | `4K`: `$0.1130` | `8K`: `$0.3402`
4. **4-Stage Paid Gate (Strict Order):**
   - Dry-run by default (`--dry-run`, prints ASCII quote, exits `0`).
   - Per-run cap check (`est_usd <= --max-cost`).
   - Cumulative slice cap check (`total_spent_usd + est_usd <= credit_slice_usd`).
   - Interactive typed **`YES`** confirmation before importing `google.genai` or sending any API request.
5. **Colab Pro A100 CU Protection:**
   - Default `scripts/colab_router.py` to dry-run; wait for user approval before `--confirm`.
   - Always trigger or remind `--shutdown` (`google.colab.runtime.unassign()`) immediately after every Colab batch (A100 ~9.59 CU/hr). In Mode B Drive-Batch, default `AUTO_SHUTDOWN_ON_COMPLETE = True`.
6. **Secrets Hygiene:** Never print, commit, or write `GEMINI_API_KEY`, `COLAB_API_TOKEN`, or `HF_TOKEN` into sidecars or logs. Pass all router strings through `redact_secret()`.
