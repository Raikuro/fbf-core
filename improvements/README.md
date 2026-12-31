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
| [038 - Break down the unexplained differences](038-break-down-unexplained-differences.md) | proposed | low |
| [046 - Review the documentation of every repository](046-review-documentation.md) | approved | medium |
| [047 - Remove the work outside the kernels](047-remove-work-outside-the-kernels.md) | done | high |
| [048 - Review the architecture and its weak points](048-review-architecture.md) | done | medium |
| [049 - Refuse the Settings That a Study Would Ignore](049-refuse-ignored-settings.md) | proposed | high |
| [050 - Use One Kernel for Part 49 and Part 52 with Constant Weights](050-one-kernel-for-constant-weights.md) | proposed | low |
| [051 - Delete Public Code That Nothing Uses](051-delete-unused-public-code.md) | proposed | low |

The order of work is in [`docs/ROADMAP.md`](../docs/ROADMAP.md#order-of-work).

The next number is 052.
