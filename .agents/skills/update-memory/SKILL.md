---
name: update-memory
description: >-
  Refresh KDP_MAP.md (<100 lines), memory-bank/active_context.md, and
  memory-bank/characters_registry.md after completing a book phase or publishing milestone.
---

# Update Memory Workflow

1. Update `memory-bank/active_context.md`: active book, exact phase, cumulative spend from `scripts/budget.py --summary`, Colab GPU status (Offline!), and single next step.
2. Update `KDP_MAP.md` tracker table ONLY (keep file strictly `< 100` lines).
3. Update `memory-bank/characters_registry.md` when a new style anchor PNG or recurring character master is locked.
4. Never paste secrets or full prompt packs into `memory-bank/` files.
