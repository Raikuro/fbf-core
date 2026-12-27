# fbf-core

Deterministic FIRE simulation and safe-withdrawal-rate research engine.

`fbf-core` is a pure Python library with **zero required third-party runtime
dependencies**. It provides a Decimal domain model, a Numba-backed simulation
engine (optional `numba` extra), study planning, SWR optimization, ERN oracle
tooling, and SQLite persistence.

---

## Installation

```bash
pip install "fbf-core[numba]"
```

Requires Python ≥ 3.13. Numba is optional for installation but required to
execute studies.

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
config = fbf.core.StudyConfiguration.from_yaml(study_data)
result = fbf.core.run_study(
    config,
    data_dir="/path/to/datasets",
    initial_wealth=Money(Decimal("1000000"), Currency.EUR),
)
```

`StudyConfiguration.from_yaml()` accepts an already-parsed mapping; it does not
parse YAML itself. Complete study configuration files are available in
[`examples/studies/`](./examples/studies/), such as
[`ern_part2.yaml`](./examples/studies/ern_part2.yaml). Replace `data_dir` with a
directory containing the canonical CSV sources documented in
[`DATASETS.md`](./DATASETS.md); the snippet is then executable.

Monetary domain values use `decimal.Decimal`. The Numba kernel converts inputs
to `float64` for execution and reconstructs reported monetary values as
`Decimal`; derived statistical metrics remain `float`. Correctness is pinned
by independent Decimal and hand-calculated oracles. See
[`ARCHITECTURE.md`](./ARCHITECTURE.md#10-key-invariants).

---

## Development

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

ruff check .
mypy --strict .
pytest -p no:cacheprovider
```

Full setup, extraction, regeneration, and validation workflows are in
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
| [`docs/EXPERIMENT_E_WORKBOOK.md`](./docs/EXPERIMENT_E_WORKBOOK.md) | On-demand Experiment E Excel verification workbook, formulas, provenance, and validation |
| [`docs/DEVELOPMENT.md`](./docs/DEVELOPMENT.md) | Development, extraction, regeneration, and validation workflows |
| [`HANDOFF.md`](./HANDOFF.md) | Current state and next step |
| [`docs/ROADMAP.md`](./docs/ROADMAP.md) | Plan by version |
| [`improvements/`](./improvements/README.md) | Open work: ideas, tasks, and known defects |
| [`docs/WORKFLOW.md`](./docs/WORKFLOW.md) | How the owner and agents work together |
| [`docs/AGENT_CLIS.md`](./docs/AGENT_CLIS.md) | External agent CLI routing and commands |
| [`docs/TEMPLATES.md`](./docs/TEMPLATES.md) | Formats for assignments, reports, decisions, and cards |
| [`AGENTS.md`](./AGENTS.md) | Contributor and coding-agent constraints |

Apart from the handoff, roadmap, and improvement cards, documentation describes
the current state of the project. Historical audits,
completed roadmaps, progress snapshots, and implementation reports are not
retained. Durable decisions, accepted limitations, and cancelled scope live in
[`docs/DECISIONS.md`](./docs/DECISIONS.md); design rationale and permanent
design-level non-goals live in [`docs/DESIGN.md`](./docs/DESIGN.md); unfinished
intended work, including deferred and conditional obligations, lives in
[`improvements/`](./improvements/README.md).

Datasets are external to the wheel. Point `--data-dir` (CLI) or the `data_dir`
Core API parameter at a directory containing the canonical CSV sources. The ERN
loader reads the fixed filenames documented in [`DATASETS.md`](./DATASETS.md)
and reconstructs an immutable `Dataset`; there is no generic JSON dataset
resolver or cache.

---

## License

MIT — see `pyproject.toml`.
