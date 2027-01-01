# FBF API Architecture

`fbf-api` runs studies in the background and stores their results. The clients run studies only through
it: they send one, get a run UUID without waiting for the run, and ask for its state later. The simulation engine
is `fbf-core`, in the root of this repository and described in [its architecture](../ARCHITECTURE.md).

---

## 1. Place in the System

```
clients (fbf-cli, fbf-ui) ──HTTP──► fbf-api ──► fbf-core
                                       │
                                       └──► PostgreSQL
```

* Dependencies point only towards Core, which never imports `fbf-api`.
* Only `fbf-api` opens the database. Clients use HTTP.
* The clients do not interpret studies: they read their files and send the content to the service,
  whose Core reads it (D014).
* Production code imports only `fbf.core` (Tier 1) and the Tier 2 modules listed in
  `tests/contract/test_boundaries.py`.

`fbf-api` contains no financial calculation. Core opens and splits a study, estimates its memory, runs a
batch, calculates trajectories, and finds the highest withdrawal rate of a completed run. The service only
summarizes the saved outcomes of each configuration (D002).

## 2. Processes

| Process | Command | What it does |
|---|---|---|
| Server | `fbf-api serve` | Answers HTTP on `127.0.0.1` only (D005). Reads and stores studies, changes runs, answers their state and results, and calculates trajectories |
| Supervisor | `fbf-api work` | Starts and watches the workers. Only one for each database |
| Worker | started by the supervisor | Runs the batches of one run, one after another |
| PostgreSQL | `docker compose up -d` | Holds the studies, the queue, and the results |

The server and the supervisor talk only through the database, so either can restart without the other
([README](README.md#run)).

The server and the supervisor read the same settings when they start, and the supervisor gives its workers what they
need. They are listed in [`README.md`](README.md#settings).

## 3. Modules

| Module | Contents |
|---|---|
| `settings.py` | Settings, read from `fbf-api.toml`, and the database URL, from the environment |
| `definitions.py` | A study as JSON to a definition of Core, and back (D014) |
| `schema.sql`, `database.py` | Tables, the connection that creates or checks them, and the pool of the server |
| `runs.py` | Runs: create, read, list, pause, cancel, resume, delete, and their results |
| `start_states.py` | Conditions on the market at the start, and the cohorts that meet them (D013) |
| `queue.py` | Batches: claim, save, fail, and return to the queue |
| `worker.py` | One worker process |
| `supervisor.py` | Which workers to start and stop |
| `trajectories.py` | Monthly values, calculated on request |
| `exports.py` | The summary and the simulations of a completed run as CSV (D012) |
| `app.py` | HTTP routes and their errors, with no SQL |
| `answers.py` | Types of the JSON answers, and how to build them |
| `middleware.py` | Checks of D005, limit of the body, and unexpected errors |
| `main.py` | Commands |

## 4. Data

| Table | One row for each |
|---|---|
| `studies` | Study definition, by its hash: the canonical text of `StudyDefinition` |
| `runs` | Run: UUID, state, data hash, Core version, plan of batches and workers, cohort dates, the state of the market at the start of each cohort, and configurations |
| `batches` | Range of cohorts of a run: state, deaths of its workers, current worker and token, and error |
| `outcomes` | Simulation: the fields of Core's `UnitOutcome`, and nothing that the study already says |
| `summaries` | Configuration of a completed run: its figures, calculated once from `outcomes` (D002) |

Monthly values are not stored. They are calculated again for one configuration, and their outcomes are
compared with the stored ones, because Core can change without a new version number (D002).

`schema_version` has a single row. An empty database gets the tables, and one of version 2 is upgraded
(D013). One with another schema version, or with the tables of another program, is refused. There are no
other migrations while no version is published.

## 5. Life of a Run

```
          ┌──────────── resume ───────────┐
          ▼                               │
queued ──► running ──► completed          │
  │           │                           │
  ├───────────┼──► failed ────────────────┤
  ├───────────┼──► paused ────────────────┘
  └───────────┴──► cancelled
```

A paused run can also become `cancelled`, or, when its last running batches end, `completed` or `failed`.

* **queued:** no batch has started since it was created or resumed. **running:** some batch has.
* **paused:** no batch starts. Those already running end and are saved.
* **cancelled:** final. Its workers are stopped. Its saved batches remain.
* **failed:** a batch raised an error, or its worker died three times. Also when three workers died before
  they took a batch, or a worker needs more than the memory limit. The run keeps the error. Its other
  workers are stopped.
* **completed:** every batch is saved. Final.
* **resume** works from `paused` and `failed`, and runs only the batches that are not saved. The run
  becomes `queued`, or `running` if a batch that was running when it was paused has not ended.

A run that is `completed`, `failed`, or `cancelled` can be deleted, with its batches and results. Whoever still
works for it finds that it does not exist, and ends without an error.

A worker that the supervisor stops, or that dies with it, does not count as a death.

## 6. Invariants

1. A batch belongs to one worker at a time, through a token that changes on each claim.
2. The outcomes of a batch and its `completed` state are written in one transaction, which requires the
   current token and a run that is `running` or `paused`. So a batch is never saved twice, and a
   worker that lost its batch cannot write.
3. A run is `completed` only when all its batches are.
4. All the batches of a run use the data hash and the Core version with which it was created. If they
   have changed, the run fails and says so.
5. The estimates of the workers alive at one time never add up to more than the memory limit of the
   service. No worker can have more private memory than its estimate (D003).
6. Each change of a run or its batches locks the row of the run first, so changes of one run happen one by
   one and cannot deadlock. The outcomes are written before that lock, because writing them takes longer.
