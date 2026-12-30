# 048 - Review the Architecture and Its Weak Points

- **Status:** proposed
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-31
- **Related:** `ARCHITECTURE.md`, `docs/DESIGN.md`, `fbf-api` 007, `fbf-cli` 011, `fbf-ui` 014

## Motivation

The owner asked for it on 2026-12-31. These are places to look at, not confirmed defects.

## Proposal

Review the engine against its priorities and its layers. Each confirmed weak point becomes a card or a decision. Start with:

- Part 49 and Part 52 have their own executors and kernels, next to the general one and the one for loans. Check whether
  the engine for loans can replace them with equal results.
- `study/configuration.py` has 1,594 lines and mixes the types of a study with the reading of YAML. Its `__post_init__` has
  a complexity of 38.
- Other complex functions: `strategy_comparator.compare` (42), `definition._encode` (41), and `_simulate_part52` (38).
- Objects are validated again each time they are built, and values change between `Decimal`, text, and `float` (card 047).
- The code of the articles (`research/`) and the general engine are in one package.

## Acceptance criteria

- [ ] Each point above is confirmed with evidence, or discarded with the reason
- [ ] The review looked for other weak points in the boundaries, the layers, and the public API
- [ ] Each confirmed one has a card or a decision
