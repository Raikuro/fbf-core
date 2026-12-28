# 022 - Remove the Domain Code That Production Does Not Use

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** improvement 023; Changes in Results Need Approval and Evidence (D007);
  Simulation Contract Ownership (D034)

## Motivation
Numba replaced the step-by-step engine, but parts of that engine remain. Verified on
2026-12-28 by searching the three repositories, no production code uses:

- `PortfolioRebalanceService`, `PortfolioMarketEvolutionService`, and
  `PortfolioWithdrawalService` in `domain/services/` (453 lines). Only tests use them.
- `SimulationState` in `execution/pipeline/simulation.py`. Only its package exports it, and
  one test uses it.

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

Two parts of the debt simulation need the same treatment:

- The `margin_call_impossible` result cannot occur. The loan limit is always below 1, so debt
  above the portfolio exceeds the limit first and ends as `depleted` or
  `margin_call_terminal`. Remove it from the kernels, the result mapping, and the
  test references.
- `tests/support/ern/debt_oracle.py` applies market growth before interest. The kernels charge
  interest first, on the previous balance. Its tests never call production code, so they pass
  despite the difference. Align it and compare it with the kernel, or delete it with its
  tests. Coordinate with 023, which relies on those tests.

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
- [x] Every remaining class of the domain and the pipeline is used in production, or is
      public API with a written reason
- [x] No test covers code that production does not use
- [x] No independent check of the kernels is lost
- [x] `margin_call_impossible` no longer exists in code or tests
- [x] `debt_oracle.py` is compared with the production kernel, or is deleted
- [x] `docs/DOMAIN.md` no longer describes unused code, and D034 is deleted

## Resolution
Policies are now immutable parameters; the tests that called `decide` run a production path
instead. `debt_oracle.py` was deleted. The results of 41,736 runs of Parts 49 and 52, with and
without the loan limit, are identical. `ExecutionSchedule.with_rebalance_cadence` stays as
public API, with its reason in its docstring.
