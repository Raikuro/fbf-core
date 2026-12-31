# 052 - Correct the Profiler and the Rules That the Code Does Not Follow

- **Status:** done
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-31
- **Related:** 046, D040

## Motivation

The review of the documents (046) found places where the code and the documents disagree and it is not clear which one is
right.

Defects of the profiler, reproduced on 2026-12-31:

- The CPU profile keeps only the last phase, because each phase starts a new one. No report includes it.
- The share of the root of the tree is its seconds multiplied by 100: 0.2259 s appears as 22.6 %.
- The `TOTAL` of the flat report adds nested phases, so 0.1 s appears as 0.2 s.

Rules that the code does not follow, confirmed by reading:

- `DESIGN.md`, "Error Isolation": a failure ends only its simulation, and is logged. In fact, any exception ends the whole
  execution (`executor.py`).
- `DOMAIN.md`: one centralized rounding policy. `Money.quantize` has a default rounding, but no policy exists.
- `ARCHITECTURE.md`, section 7: contract tests refuse legacy imports in production files. The one found covers tests only.
- `ARCHITECTURE.md`, section 8: consumers set a version constraint on Core. None does.
- The docstring of `StudyConfiguration` says that the CLI builds plans. `fbf-api` does.

## Proposal

Correct the three defects of the profiler. Correct the documents to say what the code does: a failure ends the run, which is
better than a result without some simulations; there is no rounding policy; and the constraint on Core arrives with the
release. Add `src/` to the contract test of legacy imports.

## Risks

None known. Results do not change.

## Resolution

Corrected as proposed. A report no longer stops the CPU profile, and a run that failed leaves no open phases for the next
one. The contract test of legacy imports reads `src/` too. The results of the 14 studies are equal.

## Acceptance criteria

- [x] The CPU report covers the whole execution and can be printed
- [x] The root of the tree is 100 %, and the flat total is the real time
- [x] The five rules agree with the code
