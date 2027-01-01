# Improvements

One card per idea, task, or known defect. This is the only register of open
work. Copy the card format from `TEMPLATES.md` in the `superagente-web` repository.

Statuses: `proposed`, `approved`, `in progress`, `deferred`, `done`, `discarded`. Anyone may
propose a card; the owner approves it. A discarded card links to the decision
that explains why.

Delete a card once it is `done` or `discarded`; Git keeps its text. Numbers are not
reused.

| Card | Status | Priority |
|---|---|---|
| [062 - A rare SystemError when a Numba kernel receives a tuple](062-rare-systemerror-of-numba.md) | deferred | low |
| [067 - Do Not Continue a Run with Other Code of Core](067-do-not-mix-codes-of-core.md) | done | medium |
| [068 - Hash Only the Data That a Study Reads](068-hash-only-the-data-that-a-study-reads.md) | done | medium |
| [069 - Share One Simulation Between Final Targets](069-share-the-simulation-of-final-targets.md) | done | medium |

The order of work is in [`docs/ROADMAP.md`](../docs/ROADMAP.md#order-of-work).

The next number is 070.
