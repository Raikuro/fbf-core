# fbf-core

`fbf-core` is a Python library that simulates retirement portfolios on historical market data,
to study which withdrawal rates are safe (FIRE research). The same inputs always give the same
results. It provides a Decimal domain model, a Numba-backed simulation engine, and study
planning. To find a rate, a study runs a grid of rates, and the library picks the highest one
that reaches the target.

It needs Python 3.14 or later, NumPy, Numba, and market data files. It has no command line and
no server, and it does not store results. [`fbf-api`](./api/README.md), an HTTP service in the folder `api` of this repository, imports it. The
command line (`fbf-cli`) and the web interface (`fbf-ui`) only talk to that service and do not
install this library ([`ARCHITECTURE.md`](./ARCHITECTURE.md#2-repository-overview)).

Its studies reproduce eight articles of the Safe Withdrawal Rate Series by Karsten Jeske
("Big ERN"), of [Early Retirement Now](https://earlyretirementnow.com/). The articles are listed in
[`docs/REFERENCES.md`](./docs/REFERENCES.md).

---

## Installation

The package is not published. Install it from a checkout, in a virtual environment:

```bash
pip install .
```

| Needs | For |
|---|---|
| Python 3.14 or later | |
| NumPy and Numba, which `pip` installs | The simulation engine |
| The [research data](./DATASETS.md) | Running a study. `python tools/fetch_data.py` downloads it |

The versions are in [`pyproject.toml`](./pyproject.toml).

---

## Quick Start

```python
from decimal import Decimal

import fbf.core
from fbf.core.domain import Currency, Money

# `study_data` is an already-parsed Python mapping, not YAML text.
study_data = {
    "metadata": {"name": "Example"},
    "cohorts": {"horizon_years": [30]},
    "allocation_policy": {
        "type": "ConstantAllocationPolicy",
        "equity_allocation": [0.8],
    },
    "withdrawal_policy": {
        "type": "FixedRealWithdrawalPolicy",
        "withdrawal_rate": [0.04],
    },
}
config = fbf.core.StudyConfiguration.from_mapping(study_data)
result = fbf.core.run_study(
    config,
    data_dir="data/inputs/ern",
    initial_wealth=Money(Decimal("1000000"), Currency.EUR),
)
```

`StudyConfiguration.from_mapping()` accepts an already-parsed mapping; it does not
parse YAML itself. Complete study configuration files are in
[`examples/studies/`](./examples/studies/), such as
[`ern_part2.yaml`](./examples/studies/ern_part2.yaml). Datasets are not in the
wheel: `data_dir` is a directory with the canonical CSV files of
[`DATASETS.md`](./DATASETS.md). In a checkout, `python tools/fetch_data.py` puts
them in `data/inputs/ern`, and the snippet runs as written.

Monetary domain values use `decimal.Decimal`. The Numba kernel converts inputs
to `float64` for execution and reconstructs reported monetary values as
`Decimal`; derived statistical metrics remain `float`. Correctness is pinned
by independent Decimal and hand-calculated oracles. See
[`ARCHITECTURE.md`](./ARCHITECTURE.md#10-key-invariants).

---

## Development

The setup, the quality gate, and the validation workflows are in
[`docs/DEVELOPMENT.md`](./docs/DEVELOPMENT.md).

---

## Documentation

| Document | Purpose |
|---|---|
| [`ARCHITECTURE.md`](./ARCHITECTURE.md) | System boundaries, API tiers, invariants, execution flow |
| [`docs/DESIGN.md`](./docs/DESIGN.md) | Design rationale, rejected approaches, and non-goals |
| [`docs/DECISIONS.md`](./docs/DECISIONS.md) | Durable decisions, accepted limitations, and scope decisions |
| [`docs/DOMAIN.md`](./docs/DOMAIN.md) | Domain model, policies, and invariants |
| [`docs/PROFILING.md`](./docs/PROFILING.md) | Profiling and timing instrumentation |
| [`DATASETS.md`](./DATASETS.md) | Dataset inventory, source policy, provenance, and frozen artifacts |
| [`docs/ERN_METHODOLOGY.md`](./docs/ERN_METHODOLOGY.md) | ERN methodology, published anchors, and acceptance categories |
| [`docs/REFERENCES.md`](./docs/REFERENCES.md) | The eight articles, their author, and the sources of the data |
| [`docs/UNEXPLAINED_DIFFERENCES.md`](./docs/UNEXPLAINED_DIFFERENCES.md) | Temporary: differences from the articles without a known cause |
| [`docs/DEVELOPMENT.md`](./docs/DEVELOPMENT.md) | Development setup, regeneration, and validation workflows |
| [`HANDOFF.md`](./HANDOFF.md) | Current state and next step |
| [`docs/ROADMAP.md`](./docs/ROADMAP.md) | Plan by version |
| [`improvements/`](./improvements/README.md) | Open work: ideas, tasks, and known defects |
| [`AGENTS.md`](./AGENTS.md) | Contributor and coding-agent constraints |

Documentation describes the current state of the project only; the rules that keep it
that way are in [`AGENTS.md`](./AGENTS.md#documentation).

---

## License

MIT — see [`LICENSE`](./LICENSE).
