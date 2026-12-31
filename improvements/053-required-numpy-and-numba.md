# 053 - Require NumPy and Numba, and Make the Dependencies Clear

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-31
- **Related:** D036, 054, 055

## Motivation

The documents promise a package without third-party dependencies, which can import and plan studies without the `numba`
extra. It cannot. In a new environment without packages, on 2026-12-31, `import fbf.core`, `import fbf.core.domain`, and
`import fbf.core.study` fail with `No module named 'numpy'`. `execution/strategies/drawdown.py` imports NumPy when it loads,
since commit `8ff9e5a` of 2026-11-22, and the root package imports it. With NumPy but without Numba, a study can be planned
but not run.

Numba is the only engine (D036), and the three consumers already install `fbf-core[numba]`. The owner decided on 2026-12-31
to require both.

## Proposal

- Move `numpy` and `numba` to `[project] dependencies`, and delete the `numba` extra. Change `fbf-core[numba]` to `fbf-core`
  in the three consumers, and in every document and command.
- Delete what exists only for a missing Numba: the check in `execution/__init__.py`, its tests, and imports inside
  functions that have no other reason. Keep a late import if it makes `import fbf.core` clearly faster, and measure it.
- Correct the promise in `README.md`, `ARCHITECTURE.md` (sections 3.2, 6, 8, and 10), `docs/DESIGN.md`, and `AGENTS.md`, whose
  rule 2 forbids these dependencies. The new rule: no other runtime dependency without the approval of the owner.
- Say in one place, for each repository, which Python, packages, and external programs it needs, and for what. `README.md` has
  the installation, and `pyproject.toml` the versions.
- Take YAML out of Core. It is the format in which the user writes a study, so reading it belongs to `fbf-cli` and `fbf-ui`, which
  already require PyYAML (owner, 2026-12-31). `StudyConfiguration.from_yaml` already receives a mapping, not text: rename it,
  for example to `from_mapping`. Move `load_yaml` to `fbf-cli`, its only consumer. The packaged Part 3 studies become JSON, and
  `load_part20_audit_spec` receives a mapping. PyYAML stays in the `dev` extra, for the tests and tools that read
  `examples/studies/`.

## Risks

- The first import may be slower for `fbf-cli` and `fbf-ui`, which do not simulate.
- Numba supports a new version of Python some time after its release, so it limits which one can be used.

## Tests

One test installs the built package in a new environment, without the `dev` extra, imports every public module, and runs a
small study. The shared `.venv` has every package, so it cannot find this defect.

## Acceptance criteria

- [x] `pip install .` in a new environment is enough to import Core and run a study
- [x] The three consumers install and pass their gates without the extra
- [x] No document or message mentions the extra, or promises zero dependencies
- [x] The time of `import fbf.core` is measured before and after
- [x] No module in `src/` of Core imports `yaml`, and a contract test checks it
- [x] `fbf-cli` and `fbf-ui` still read the same YAML studies, with equal definitions

## Resolution

Done. `import fbf.core` takes 0.12 seconds before and after. The 21 studies of Core and of the CLI give equal definitions.
