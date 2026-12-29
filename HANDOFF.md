# Handoff

Where things stand now. The coordinator rewrites this file at the end of each block and
always before stopping. It holds one current state, not a log: Git keeps earlier ones.

- **Done last:** card 010. Every experiment of the eight articles has a test or a written reason
  not to ([list](docs/ERN_METHODOLOGY.md#4-article-experiments)), and the 3,143 values of the
  published tables are
  [classified](docs/ERN_METHODOLOGY.md#classification-of-the-published-values): 2,418 reproduced,
  368 explained, and 357 unexplained, all small. Part 52 has all the loan rules of the article.
- **In progress:** nothing.
- **Waiting for the owner:** two answers that block nothing. (1) Whether the studies of 2017
  (Parts 19 and 20) should use the
  [fitted future returns](docs/ERN_METHODOLOGY.md#parts-19-and-20-with-article-data), which
  reproduce more values but which the article does not state; now they do not. (2) The review of
  [`docs/UNEXPLAINED_DIFFERENCES.md`](docs/UNEXPLAINED_DIFFERENCES.md); add to it any difference
  from an article that has no explanation.
- **Decided:** a configurable maximum LTV, 100 % by default, and a run that exceeds it fails
  (D023). PostgreSQL; no Airflow or Redis for now; `fbf-api` is the only entry point and
  returns a run UUID at once; Part 42 is compared with its published tables.
- **Next step:** step 12 of the [order of work](docs/ROADMAP.md#order-of-work): card
  [013](improvements/013-credit-articles.md). Do not fix cards 003 to 005 on their own. The persistence layer also has duplicated code, left alone because 019
  removes it: `_save_policy` repeats `_serialize_policy`, attempt validation is repeated
  three times, `serializers.py` repeats repository functions, and `load_execution_result`
  has its own unit-to-context translation next to `execution/_unit_context.py`.

## Known test failures

None.

## Environment notes

- The full gated suite passed on 2026-12-29, before the merge of card 010. Its time and memory are
  in [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md#5-functional-validation).
- `superagente-web` must be cloned next to this repository.
- Quotas are in `../AGENT_AVAILABILITY.md`, outside Git. Read it before calling any
  implementer.
- The `.venv` uses Python 3.14, while CI uses 3.13 and runs only for releases (D040).
- The full suite takes about 4 minutes with `tools/run-tests.sh -j 6`.
- When an assertion fails in a test that holds a large study, pytest can print the whole
  study and use more than 9 GB. Run the suite under a memory limit, for example
  `systemd-run --user --scope -p MemoryMax=8G tools/run-tests.sh -j 3`, and do not run
  it next to another heavy process.
