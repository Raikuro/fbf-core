# fbf-core

`fbf-core` is a service that simulates retirement portfolios on historical market data, to study which
withdrawal rates are safe (FIRE research). It runs the studies in the background, stores their results in PostgreSQL,
and answers over HTTP. A study is a set of retirement simulations, and the same inputs always give the same results.

It runs on your own computer. Its clients are [`fbf-cli`](https://github.com/Raikuro/fbf-cli) (commands) and [`fbf-ui`](https://github.com/Raikuro/fbf-ui) (web pages). The
command of the service is `fbf-api`, and the simulation engine, `fbf.core`, is a part of it that nothing else uses
([`ARCHITECTURE.md`](ARCHITECTURE.md)).

Its studies reproduce eight articles of the Safe Withdrawal Rate Series by Karsten Jeske
("Big ERN"), of [Early Retirement Now](https://earlyretirementnow.com/). The articles are listed in
[`docs/REFERENCES.md`](docs/REFERENCES.md).

## Requirements

| Needs | For |
|---|---|
| Linux, and Python 3.14 or later | |
| Docker | PostgreSQL, also in the tests |
| The [research data](DATASETS.md), which `tools/fetch_data.py` downloads | Running a study |

`pip` installs the rest: NumPy and Numba for the engine, FastAPI and Uvicorn for the server, and `psycopg` for PostgreSQL. The versions
are in [`pyproject.toml`](pyproject.toml).

## Install

The package is not published. In a checkout of this repository:

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/python tools/fetch_data.py  # the research data that the studies read
```

For the development tools use `-e ".[dev]"` instead of `-e .`. Then run the
[quality gate](AGENTS.md#quality-gate).

## Database

`.env` holds the password and the port of the development database. `compose.yaml` runs PostgreSQL on
`127.0.0.1` only.

```bash
cp .env.example .env
# Edit .env and set FBF_API_DB_PASSWORD.
docker compose up -d --wait
```

The data is in a volume of Docker. To keep it in a directory, for example on another disk, create the directory
and set the two lines of `.env.example` for it before the first start. If the directory is missing, because its disk is
not mounted, PostgreSQL does not start. So do not use the mount point itself, which exists without the disk. Changing the directory later does not move the data.

Use that password in the database URL:

```bash
export FBF_API_DATABASE_URL="postgresql://fbf:your-password@127.0.0.1:5432/fbf"
```

## Settings

[`fbf-api.toml`](fbf-api.toml) holds the settings, and explains each one. The commands read it from the
current directory, or from the path in `FBF_API_CONFIG`. Restart both after changing it.

| Setting | Default | Meaning |
|---|---|---|
| `data_dir` | required | Directory with the datasets |
| `port` | 8765 | Port of the server |
| `max_configurations` | 10,000 | Largest number of configurations of a study (D062) |
| `memory_limit_mb` | half of the physical memory | MiB for all the workers together |
| `max_workers` | cores that the process may use (D066) | Workers at one time |

The database URL is not in the file, because it holds the password. It is in the environment variable
`FBF_API_DATABASE_URL`.

## Run

Start one supervisor to run the queued studies, and the server to answer HTTP:

```bash
.venv/bin/fbf-api work   # in one terminal
.venv/bin/fbf-api serve  # in another terminal
```

The server listens only on `127.0.0.1`, at the port of the settings, `http://127.0.0.1:8765` by default, with its API documentation at
`/docs`. It has no authentication and only accepts requests with a local `Host`. While PostgreSQL is
stopped, the server keeps running, answers 503 to what needs the database, and recovers when it returns. A study sent with no supervisor
running stays `queued`, and `/health` says in `supervisor_running` whether there is one. Closing the terminal of the
supervisor stops it, unless it was started with `nohup`.

## Studies

A client reads its study file and sends the content as JSON to `POST /definitions`, with dates as ISO
text. It needs neither the database nor the data files:

| Field of the body | Default | Meaning |
|---|---|---|
| `study` | required | The content of a study file. Whole numbers, such as a horizon in years, are numbers. Other numbers are numbers or text |
| `initial_wealth` | `"1000000"` | Starting capital in EUR, as text |
| `search_rates` | `false` | Replace the withdrawal rates by 0 to 10 % in steps of 0.001, to find the highest safe one. A study with `experiments` is refused |

The answer has `definition`, the text that `/estimates` and `/runs` take as it is; its `definition_hash`;
`study_name`; `configurations`, their number; and `study`, the study as Core understood it, with its
defaults written. In `study`, each decimal setting of Core is a text without exponent, such as `"0.04"`,
so that no digit is lost, and each date is an ISO text. A client can show them, write them in a YAML study
file, and send them back with the same `initial_wealth`: the study reads the same, with the same hash. The
values of
`allocation_policy.configurations` keep the type that they were sent with.

A study that Core refuses gets 400 with the code `invalid_definition` and the words of Core. The limit of
configurations is checked by `/estimates` and `/runs`, not here.

A study can bring its own data for any series ([rules](DATASETS.md#data-that-a-study-brings)). A study file
names paths in `dataset.files`, but the service takes the SHA-256 of each file there, so send the files first:

```bash
curl -sS -X POST -H 'Content-Type: text/csv' --data-binary @cpi.csv http://127.0.0.1:8765/files
```

The answer is `{"sha256": "..."}`. A file that is not a valid series gets 400 with the code `invalid_file`. Sending the same file
again changes nothing, and files are never deleted. `GET /files/{sha256}` gives the file back. `fbf-cli` and
`fbf-ui` do this by themselves.

`GET /runs/{uuid}/study` gives `study` and `initial_wealth` of a run in the same form. It answers 409 with
the code `study_unreadable` if the installed Core cannot read its definition. A definition that a client
did not get from `/definitions` may have settings that a study file cannot express: compare the hashes.

## Example

Read a YAML study that brings no data files. Reading YAML needs PyYAML, which the service does not:

```bash
.venv/bin/pip install pyyaml
.venv/bin/python - <<'PY'
import json
from datetime import date
from pathlib import Path
import yaml

study = yaml.safe_load(Path("examples/studies/ern_part49.yaml").read_text())
Path("request.json").write_text(json.dumps({"study": study}, default=date.isoformat))
PY

curl -sS -X POST -H 'Content-Type: application/json' --data-binary @request.json \
  http://127.0.0.1:8765/definitions |
  python3 -c 'import json, sys; sys.stdout.write(json.load(sys.stdin)["definition"])' > study.json
```

Send it, read the run, wait until it completes, and read its results, outcomes, and one trajectory:

```bash
uuid=$(curl -sS -X POST \
  -H 'Content-Type: application/json' \
  --data-binary @study.json \
  http://127.0.0.1:8765/runs |
  python3 -c 'import json, sys; print(json.load(sys.stdin)["uuid"])')

curl -sS "http://127.0.0.1:8765/runs/$uuid"
# Repeat until "state" is "completed".

curl -sS "http://127.0.0.1:8765/runs/$uuid/results"
curl -sS "http://127.0.0.1:8765/runs/$uuid/outcomes?limit=5"
curl -sS "http://127.0.0.1:8765/runs/$uuid/trajectories?configuration_index=0&first_cohort=0&cohorts=1"
```

Save the figures of each configuration, and every simulation, as CSV. Both take `configuration_index` to have only
one configuration:

```bash
curl -sSf -o summary.csv "http://127.0.0.1:8765/runs/$uuid/summary.csv"
curl -sSf -o outcomes.csv "http://127.0.0.1:8765/runs/$uuid/outcomes.csv"
```

A file is whole only if `curl` ends without an error.

Delete a run that has ended, with all its results. It cannot be undone:

```bash
curl -sS -X DELETE "http://127.0.0.1:8765/runs/$uuid"
```

Money, rates, and shares are strings in JSON, so that no digit is lost; drawdowns are numbers. Times are ISO 8601 with a time zone. To only see
the size and memory plan of a study, send the same body to `POST /estimates`.

## Highest Withdrawal Rate

To find the highest withdrawal rate that a share of the cohorts survives, send a study with the rates to
test, such as 0, 0.001, ... 0.1. When it is completed, ask for any target:

```bash
curl -sS "http://127.0.0.1:8765/runs/$uuid/highest-rates?target=0.95"
```

The target is above 0 and at most 1. There is one answer for each combination of the other parameters: the
highest tested rate for which it and every lower one reach the target. The precision is the step between the
rates.

## Results by the Market at the Start

`/results` and `/highest-rates` give the figures of the cohorts that start in one state of the market, with
the parameter `start`, which can be repeated. All the conditions must hold:

```bash
curl -sS -G "http://127.0.0.1:8765/runs/$uuid/results" --data-urlencode "start=cape>20"
curl -sS -G "http://127.0.0.1:8765/runs/$uuid/highest-rates" -d target=0.95 \
  --data-urlencode "start=cape<=20" --data-urlencode "start=drawdown>0.1"
```

A condition is `cape` or `drawdown`, then `<`, `<=`, `>`, `>=`, or `=`, then a number that is not negative.
`cape=none` chooses the cohorts without CAPE, such as those that start in projected months; no condition
with a number chooses them. `drawdown` is the fall of the real equity index from its highest level, as a
fraction: 0 at the peak, and 0.1 for 10 % below it. A study with one more year of work takes the state at the
start of the work.

Both answers say in `cohorts` how many cohorts they cover. A condition that no cohort meets is an error. A run
saved without the state of its cohorts answers only without `start`: to have it, run the study again.

## Development

The setup, the quality gate, and the validation workflows are in
[`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md).

## Documentation

| Document | Purpose |
|---|---|
| `/docs` of the running server | HTTP requests and answers |
| [`ARCHITECTURE.md`](./ARCHITECTURE.md) | The engine and the service: boundaries, invariants, execution, processes, and data |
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
