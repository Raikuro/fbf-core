# Handoff

Where things stand now. The coordinator rewrites this file at the end of each block and
always before stopping. It holds one current state, not a log: Git keeps earlier ones.

- **Done last:** card 012. Parts 1, 2, 3, 19, 20, and 42 have a
  [study with the data of their time](docs/ERN_METHODOLOGY.md#studies-with-the-data-of-each-article),
  and all the published tables of Parts 19 and 20 are compared.
- **In progress:** nothing.
- **Waiting for the owner:** approval of cards
  [027](improvements/027-active-glidepath-peak.md) (peak of the active glidepaths) and
  [028](improvements/028-fee-parts-19-20.md) (fee of two studies), and their place in the order of
  work. Both should go before 010, which tests those articles. The owner will review
  [`docs/UNEXPLAINED_DIFFERENCES.md`](docs/UNEXPLAINED_DIFFERENCES.md) later; add to it any
  difference from an article that has no explanation.
- **Decided:** a configurable maximum LTV, 100 % by default, and a run that exceeds it fails
  (D023). PostgreSQL; no Airflow or Redis for now; `fbf-api` is the only entry point and
  returns a run UUID at once; Part 42 is compared with its published tables.
- **Next step:** step 10 of the [order of work](docs/ROADMAP.md#order-of-work), card
  [023](improvements/023-part52-production-optimizer.md). Do not fix cards
  003 to 005 on their own. The persistence layer also has duplicated code, left alone because 019
  removes it: `_save_policy` repeats `_serialize_policy`, attempt validation is repeated
  three times, `serializers.py` repeats repository functions, and `load_execution_result`
  has its own unit-to-context translation next to `execution/_unit_context.py`.

## Known test failures

None.

## Environment notes

- `superagente-web` must be cloned next to this repository.
- Quotas are in `../AGENT_AVAILABILITY.md`, outside Git. Read it before calling any
  implementer.
- The `.venv` uses Python 3.14, while CI uses 3.13 and runs only for releases (D040).
- The full suite takes about 4 minutes with `tools/run-tests.sh -j 6`.
  `test_part52_workbook_exact_optimizer.py` alone takes about 75 s.
- When an assertion fails in a test that holds a large study, pytest can print the whole
  study and use more than 9 GB. Run the suite under a memory limit, for example
  `systemd-run --user --scope -p MemoryMax=8G tools/run-tests.sh -j 3`, and do not run
  it next to another heavy process.
