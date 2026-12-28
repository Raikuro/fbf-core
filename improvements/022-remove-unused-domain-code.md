# 022 - Remove the Domain Code That Production Does Not Use

- **Status:** approved
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** Changes in Results Need Approval and Evidence (D007); Simulation Contract Ownership (D034)

## Motivation
Numba replaced the step-by-step engine, but parts of that engine remain. Verified on
2026-12-28 by searching the three repositories, no production code uses:

- `PortfolioRebalanceService`, `PortfolioMarketEvolutionService`, and
  `PortfolioWithdrawalService` in `domain/services/` (453 lines). Only tests use them.
- `SimulationState` in `execution/pipeline/simulation.py`. Only its package exports it, and
  one test uses it.
- The `margin_call_impossible` state of the debt kernels. When the loan exceeds the portfolio,
  the liquidation sells everything first, so the path always ends as `depleted`.

Docstrings and comments in `src/` also name steps that do not exist, such as
`LTVEvaluationStep`, `InterestAccrualStep`, and `LoanRepaymentStep`.

The last simplification left the three services in place because `docs/DOMAIN.md` documents
them as part of the model. D034 also protects `SimulationState`. Neither is a reason to keep
code that nothing runs: the document must follow the code.

## Proposal
The owner's rule: code that production does not use has no tests, and obsolete parts of the
model are removed.

Search the domain and the pipeline for code used only by tests or by nothing, including the
`decide` methods of the policies, which no code in `src/` calls. Delete the code together
with its tests, and correct `docs/DOMAIN.md`.

Write the rule in `AGENTS.md`, next to the one that forbids deleting tests to make them
pass, so that the two are not confused.

## Risks
- The independent oracles are not production code, but they check it, so they stay. If one
  uses a deleted class, give the oracle its own calculation first.
- Some names may be public API. Removing them needs a minor version.

## Tests
- Each remaining oracle still compares its results with the production kernel.
- The three repositories pass their tests.

## Acceptance criteria
- [ ] Every remaining class of the domain and the pipeline is used in production, or is
      public API with a written reason
- [ ] No test covers code that production does not use
- [ ] No independent check of the kernels is lost
- [ ] `docs/DOMAIN.md` no longer describes unused code, and D034 is deleted
