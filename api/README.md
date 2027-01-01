# FBF API

Service that runs the studies of the FIRE Backtesting Framework in the background and stores their
results in PostgreSQL. A study is a set of retirement simulations.

It is an HTTP service on your own computer. It imports `fbf-core`, the Python library that does the
simulations. The clients `fbf-cli` (commands) and `fbf-ui` (web pages) talk to it over HTTP, and do not
use Core themselves.

## Requirements

| Needs | For |
|---|---|
| Linux, and Python 3.14 or later | |
| Docker | PostgreSQL, also in the tests |
| `fbf-core`, which installs NumPy and Numba, from the root of this repository | Running the studies, and their data |
| FastAPI and Uvicorn | The HTTP server |
| `psycopg` and `psycopg-pool` | The connection to PostgreSQL |

## Install

In the folder `api` of the repository, with its own virtual environment:

```bash
python3 -m venv .venv
.venv/bin/python ../tools/fetch_data.py  # the research data that the studies read
.venv/bin/pip install -e .. -e .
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
| `data_dir` | required | Directory with the datasets of Core |
| `port` | 8765 | Port of the server |
| `max_configurations` | 10,000 | Largest number of configurations of a study (D007) |
| `memory_limit_mb` | half of the physical memory | MiB for all the workers together |
| `max_workers` | cores that the process may use (D011) | Workers at one time |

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

`GET /runs/{uuid}/study` gives `study` and `initial_wealth` of a run in the same form. It answers 409 with
the code `study_unreadable` if the installed Core cannot read its definition. A definition that a client
did not get from `/definitions` may have settings that a study file cannot express: compare the hashes.

## Example

Read a YAML study. Reading YAML needs PyYAML, which the service does not:

```bash
.venv/bin/pip install pyyaml
.venv/bin/python - <<'PY'
import json
from datetime import date
from pathlib import Path
import yaml

study = yaml.safe_load(Path("../examples/studies/ern_part49.yaml").read_text())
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
