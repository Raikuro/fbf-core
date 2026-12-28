# Improvements

One card per idea, task, or known defect. This is the only register of open
work. Copy the card format from `TEMPLATES.md` in the `superagente-web` repository.

Statuses: `proposed`, `approved`, `in progress`, `done`, `discarded`. Anyone may
propose a card; the owner approves it. A discarded card links to the decision
that explains why.

Delete a card once it is `done` or `discarded`; Git keeps its text. Numbers are not
reused.

| Card | Status | Priority |
|---|---|---|
| [003 - Persist policies without losing parameters](003-lossless-policy-persistence.md) | approved | high |
| [004 - Persist every planned-unit field](004-lossless-unit-persistence.md) | approved | high |
| [005 - Retry only SQLite lock errors](005-retry-only-lock-errors.md) | approved | low |
| [006 - Move the research data and fixtures out of the repository](006-separate-research-data.md) | approved | low |
| [007 - Profile how splitting a study affects performance](007-profile-split-execution.md) | approved | high |
| [008 - List Every Experiment of the Eight Articles](008-article-experiment-matrix.md) | approved | high |
| [009 - Build Every Shipped Study](009-build-every-shipped-study.md) | approved | high |
| [010 - Test Every Article in Core](010-article-tests-in-core.md) | approved | high |
| [011 - Run Parts 1, 2, and 3 as One Grid](011-shared-success-grid.md) | approved | medium |
| [012 - Run Each Article with the Data of Its Time](012-article-era-datasets.md) | approved | high |
| [013 - Credit the Articles and Remove Spreadsheet References](013-credit-articles.md) | approved | medium |
| [014 - Define a Study That Can Be Stored and Repeated](014-study-definition-identity.md) | approved | high |
| [015 - Run a Study in Independent Cohort Batches](015-cohort-batches.md) | approved | high |
| [016 - Estimate the Memory of a Run before Starting It](016-estimate-memory.md) | approved | high |
| [017 - Create fbf-api to Run Studies in the Background](017-create-fbf-api.md) | approved | high |
| [018 - Store Runs in PostgreSQL](018-store-runs-postgresql.md) | approved | high |
| [019 - Remove SQLite Persistence from Core](019-remove-core-persistence.md) | approved | medium |
| [020 - Split the Study Builder](020-split-study-builder.md) | approved | low |
| [022 - Remove the Domain Code That Production Does Not Use](022-remove-unused-domain-code.md) | approved | high |
| [023 - Optimize Part 52 in Production and Remove the Test-Only Optimizers](023-part52-production-optimizer.md) | approved | high |
| [024 - Align the Part 49 Loan Calculation with ERN](024-align-part49-debt-calculation.md) | approved | medium |

The order of work is in [`docs/ROADMAP.md`](../docs/ROADMAP.md#order-of-work). Cards 003 to
005 are not fixed on their own: 014, 018, and 019 replace the code they describe.

The next number is 025.
