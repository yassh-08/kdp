---
name: model-handoff
description: >-
  Write a bounded (<1,500 token) HANDOFF.md snapshot when switching models or ending a
  long session so the next session resumes cleanly with zero re-scanning.
---

# Bounded Session Handoff (`HANDOFF.md`)

Keep `HANDOFF.md` strictly `< 1,500` tokens with only 5 sections:
1. **Active Book & Track:** Slug, trim, pages, language, current phase.
2. **Completed Since Last Handoff:** Bullet list of exact files created/verified + pytest pass counts.
3. **Budget & GPU State:** `$` spent from `$10.00` slice (`scripts/budget.py --summary`), Colab GPU Offline confirmation.
4. **Open Blockers / Decisions:** Concrete items waiting for user input.
5. **Single Next Step:** Exact PowerShell 5.1 command or Colab cell to run next.
