# Decisions

The decisions in force, and the alternatives rejected. When one changes, rewrite it in place under the
same number. When it no longer applies, delete it. Git keeps the old text.

| No. | Decision |
|---|---|
| D001 | [PostgreSQL for the data and the queue](#d001-postgresql-for-the-data-and-the-queue) |
| D002 | [Store outcomes and calculate trajectories](#d002-store-outcomes-and-calculate-trajectories) |
| D003 | [One supervisor, and workers for one run](#d003-one-supervisor-and-workers-for-one-run) |
| D004 | [Pause, cancel, and resume](#d004-pause-cancel-and-resume) |
| D005 | [Only this computer](#d005-only-this-computer) |
| D006 | [A rate search is a study](#d006-a-rate-search-is-a-study) |
| D007 | [At most 10,000 configurations](#d007-at-most-10000-configurations) |
| D008 | [Settings in one file](#d008-settings-in-one-file) |
| D009 | [The directory of the database](#d009-the-directory-of-the-database) |
| D010 | [Only PostgreSQL in Docker](#d010-only-postgresql-in-docker) |
| D011 | [One worker for each core](#d011-one-worker-for-each-core) |
| D012 | [The service writes the CSV](#d012-the-service-writes-the-csv) |
| D013 | [Groups by the market at the start](#d013-groups-by-the-market-at-the-start) |
| D014 | [The service reads the studies](#d014-the-service-reads-the-studies) |

---

## D001. PostgreSQL for the Data and the Queue

**Decision:** PostgreSQL holds the studies, the runs, the queue of batches, and the results. Only
`fbf-api` uses it. The code uses SQL through `psycopg`, without an ORM. `compose.yaml` fixes its version.

**Why:** Several workers take batches and write at once, and a batch and its state must be saved in one
transaction. Progress is a few writes for each batch, which the database can hold.

**Alternatives rejected:** SQLite, because it allows one writer at a time. DuckDB and Parquet, because
they do not suit a queue or frequent small writes. Redis and Airflow, because they add services that
this volume does not need.

**Consequence:** A PostgreSQL server must be running, also for the tests, which start an empty one and
remove it.

---

## D002. Store Outcomes and Calculate Trajectories

**Decision:** Each simulation is one row with its outcome. Monthly values are calculated when somebody
asks, for one configuration and a limited number of cohorts, and only if their outcomes are equal to
those stored.

**Why:** What took space was what was stored, not the engine: 415 KB for each simulation of 30 years with
its monthly values, or about 195 GB for the grid of 313,020 simulations. With this decision, that grid takes
37 MB: 23 MB of rows and 14 MB of their index. With 8 workers it is run and stored in 3.7 seconds (measured
on 2026-12-29).

A row holds the internal number of its run, and the indexes of its configuration and its cohort, which are
the only key. The run holds what is equal in all its rows, such as the currency.

The database calculates the figures of each configuration from those rows, and saves them when the run is
completed. The means are exact sums divided once, to 28 digits, so they equal those that a client calculates from
the simulations. For the 6,573,420 simulations of the largest study, calculating them takes 6 seconds, and reading
them 0.04. They need 600 kB, next to 759 MB in all (measured on 2026-12-31, with the database on disk). Adding the
drawdowns as floating point would save 1.2 seconds, but their last digits would depend on the order of the rows.

The last worker saves them just after it completes the run, in another transaction. In the same one, it would keep
the run locked for those seconds, which stops the supervisor and a cancellation, and an error would lose a
finished batch. If that worker dies, the first reader saves them. A run that is not completed is always calculated.

A run that has ended can be deleted, which takes 3 seconds for the largest one. PostgreSQL uses the space again for
other runs. A vacuum gives back to the disk only the empty end of the table, and nothing of the index. The deletion locks the run, so the supervisor waits for it if a worker of that run
has just ended. A client that lists the runs gets a 404 if the last one of its page is deleted, and starts again. The
study stays, because another run may share it.

**Alternatives rejected** (measured on 2026-12-31 with 400,000 simulations): binary `COPY` saves less than 0.5 %
of the time of a run. `double precision` for the wealth saves 7 % of the space, and the sums would not be exact.
The primary key stays, although the token already stops a batch from being saved twice: its index serves the pages
of the outcomes, and it is a second guard.

A run stores the version of Core that it was created with, and no other version runs its batches or its trajectories. A
hash of the source files of Core was rejected, because a released version always names the same code.

**Consequence:** After a change of data or of Core, the trajectories of an old run may be refused. Run the
study again. During development the version is always `0.1.0.dev0`, so a run that is resumed after changing Core mixes
the results of both. After such a change, run the study again instead of resuming it.

---

## D003. One Supervisor, and Workers for One Run

**Decision:** One permanent supervisor starts the workers. A worker is a process that runs many batches
of a single run and ends when none is left. Runs are served in order of arrival: a later run gets
workers only when the earlier ones that are not paused have no batch waiting. The number of workers follows from the memory
estimate of the run, the memory limit of the service, and the cores (D011).

Each worker has a hard memory limit, which is its estimate, applied to its private memory with
`RLIMIT_DATA`. It runs with one thread. An allocation over the limit fails, and the run fails saying that
the worker ran out of memory.

**Why:** A process keeps memory after it runs a study, so a worker shared by different runs would need the
limit of the largest one, and idle workers would hold about 160 MB each. A new worker costs about 0.35
seconds, once for each run. With a single supervisor, a batch is interrupted if its worker is not one of
those that this supervisor has alive, so it returns it to the queue without waiting for a timeout. It
looks for them at its start and in each round.

A worker also shows about 120 MiB of resident file pages, almost all of them libraries. All the workers
share them and Linux can discard them, so they are not part of the limit. The estimate of Core includes
them, which leaves a margin. In MiB, the largest of all the workers of each study, which ran up to 40
batches, and started without the compiled kernels (2026-12-29):

| Study | Estimate and limit | `VmData`, which is limited | Peak resident, with files |
|---|---:|---:|---:|
| `ern_grid` | 272 | 182 | 250 |
| `ern_part2` | 259 | 172 | 231 |
| `ern_part3_replication` | 285 | 192 | 255 |
| `ern_part19` | 375 | 257 | 331 |
| `ern_part20` | 341 | 157 | 253 |
| `ern_part42` | 278 | 166 | 247 |
| `ern_part49` | 303 | 210 | 273 |
| `ern_part52` | 377 | 243 | 343 |
| `ern_success_grid_2016` | 261 | 167 | 236 |

With the default threads, `VmData` is about 550 MiB larger on a computer with 16 processors, because each
thread reserves memory that it does not use. This is why a worker has one thread.

**Limits:** Nothing starts the supervisor again if it dies. `/health` says that there is none, no result is lost, and the
next start continues the runs. A
worker that hangs keeps its run active until somebody cancels it.

**Alternatives rejected:** Permanent workers shared by all runs, for the reason above. A time limit for a batch,
because no batch is known to hang, and a wrong limit would stop a correct one. Leases with a
heartbeat, which are needed only with several supervisors. For the memory limit: polling the resident
memory, which counts the shared files, that are not memory of the worker, and would miss a peak between
two polls. A cgroup through `systemd-run --user`, which needs a user session of systemd, and kills the worker
without a message.

---

## D004. Pause, Cancel, and Resume

**Decision:** Pausing lets the running batches end and starts no more. Cancelling is final. A run can be
resumed when it is paused or failed.

**Why:** Stopping for a while and giving up are different requests, and `cancelled` would mean nothing if
the run could continue.

---

## D005. Only This Computer

**Decision:** The server listens only on the loopback address, with no setting to change it, and has no
authentication. It refuses a request whose `Host` is not local, a change whose `Origin` is not local,
and a study that is not sent as `application/json`.

**Why:** Without authentication, another computer must not reach it. A web page open in the browser of the
same computer could, and those checks stop it.

---

## D006. A Rate Search Is a Study

**Decision:** To search for a withdrawal rate, the study runs a grid of rates, from 0 to 10 % in
steps of 0.001. A client asks for the grid with `search_rates` in `POST /definitions`, and sends the definition that it
gets. When the run is completed, `/runs/{uuid}/highest-rates` gives the highest rate for which it and
every lower one reach a target. Core calculates it, and D048 of `fbf-core` has the reasons and the measurements.

**Why:** A study already has a definition, an estimate, a queue, pause, and resume. One run answers any target.

**Alternative rejected:** A new kind of run, with its own definition, tables, and results.

---

## D007. At Most 10,000 Configurations

**Decision:** A study with more configurations than `max_configurations` is refused with 422 by `/estimates` and `/runs`,
before they are built. `/definitions` only counts them. The default is 10,000, which the owner chose. A configuration is one combination of the parameters;
cohorts and simulations are not limited. Core also limits the size of the texts in a configuration. A run that was accepted is not checked again.

**Why:** Core builds every configuration to open a study, so a mistake could use all the memory: 11 million,
from a definition of 54 KB, need more than 3 GiB. The largest article study has 3,780. A search for a rate has
101 for each combination of its other parameters.

**Consequence:** A larger study needs a higher limit. Measured on 2027-01-01, opening one of 252,000 takes
about 500 MiB. With 1,739 cohorts, each 10,000 configurations also take about 2 GB in the database (D002).

---

## D008. Settings in One File

**Decision:** `fbf-api.toml` holds every setting except the database URL, which is only in the environment. An
unknown name in the file is an error.

**Why:** The owner wants the limits in one clear place. The URL holds the password, which must not be in a
file that Git keeps. A wrong name would otherwise leave a default in use without saying so.

**Alternative rejected:** Environment variables for the other settings too, because two places for the same
value need an order between them.

---

## D009. The Directory of the Database

**Decision:** PostgreSQL keeps its data in a volume of Docker, unless `.env` sets a directory and adds `compose.directory.yaml`.
PostgreSQL does not start if that directory is missing. There is no backup: the data is public, and the studies can be run
again.

**Why:** The owner prefers the SATA SSD of the computer to its NVMe, which showed errors in the kernel log and high
temperatures. The cost is small. The largest study, of 6,573,420 simulations, was run twice on each disk with 8 workers, on
2026-12-31, from sending it until it was completed:

| | NVMe | SATA SSD |
|---|---:|---:|
| Time of the run | 42.6 and 42.1 s | 43.5 and 42.9 s |
| Waiting for the disk, added over all the workers | 1.5 and 1.5 s | 3.7 and 3.2 s |

**Limit:** The directory must be inside the disk, not its mount point ([README](../README.md#database)).

**Alternatives rejected:** The short form of a volume in `compose.yaml`, with one setting, because Docker then creates a
missing directory: without the disk mounted, it would start an empty database on another one. The option that prevents it, in
`compose.yaml` itself, makes Compose print a warning for whoever uses the volume.

---

## D010. Only PostgreSQL in Docker

**Decision:** The server, the supervisor, and the clients run directly on the computer. `fbf-core` is a library, and has no image.

**Why:** In a container, the same studies took 9 to 18 % longer, with equal results. Measured on 2026-12-31 with the same versions of
Python and of the packages, and the database outside both. Seconds, mean of two runs, except the largest study with one worker, run once:

| Study | Workers | Computer | Container | Processors in use | Memory of the workers and the supervisor, MiB |
|---|---:|---:|---:|---:|---:|
| `ern_grid`, 313,020 simulations | 1 | 20.6 | 24.0 | 0.96 and 0.96 | 174 and 171 |
| | 16 | 4.1 | 4.5 | 12.8 and 13.0 | 1,847 and 1,806 |
| `ern_success_grid_2016`, 6,573,420 simulations | 1 | 272.4 | 315.2 | 0.96 and 0.97 | 169 and 166 |
| | 8 | 43.3 | 49.5 | 7.4 and 7.5 | 964 and 939 |
| | 16 | 42.3 | 47.5 | 13.6 and 13.8 | 1,860 and 1,790 |

With 8 workers, `ern_grid` took 3.8 and 4.4 seconds, once each. Compiling the kernels on the first run adds about half a second in both.

The container does not lose processors. The cause is its Python: that of the official image is built for any x86-64 processor, and
that of the system for x86-64-v3. The Python of the system inside a container is as fast as outside it, and that of the image takes 19 %
longer for one batch. Turning off the filter of system calls changes nothing.

**If this changes,** the image needs these:

- `cpuset`, not `--cpus`. With `--cpus 4`, the service still counts the 8 cores of the computer, and would start 8 workers.
- `memory_limit_mb` in its settings: the default is half of the memory of the computer, not of the limit of the container.
- `network_mode: host`, because the server listens only on 127.0.0.1 (D005).
- `NUMBA_CACHE_DIR` in a volume, and a base image of Debian, because Numba has no packages for Alpine.

The supervisor works as process 1, and ends in less than half a second with `docker stop`.

---

## D011. One Worker for Each Core

**Decision:** By default, the service starts at most one worker for each core that the process may use, even if a core has two threads.
Without the topology of the processor in `/sys`, it counts threads. `max_workers` sets another number.

**Why:** On 8 cores with two threads each, 16 workers save 1 second in the largest study, and use twice the memory. Measured on
2027-01-01, mean of two runs, or of three for `ern_grid` with 8 workers, with equal results:

| Workers | `ern_grid`, 313,020 simulations | `ern_success_grid_2016`, 6,573,420 simulations | Memory of the workers and the supervisor in the second, MiB |
|---:|---:|---:|---:|
| 8 | 4.0 s | 41.1 s | 980 |
| 10 | 4.1 s | 40.0 s | 1,170 |
| 12 | 4.2 s | 39.8 s | 1,389 |
| 16 | 4.0 s | 40.1 s | 1,850 |

The cores are the limit, and not the database: the engine alone, in processes without the service, is only 4 % faster with 16 than
with 8.

**Alternative rejected:** 12 workers, 3 % faster in the largest study, with 40 % more memory. It is a number of this computer, and not a rule.

---

## D012. The Service Writes the CSV

**Decision:** `/runs/{uuid}/summary.csv` and `/runs/{uuid}/outcomes.csv` give a completed run as CSV, and the clients save
those bytes. The simulations are read a page at a time, from one snapshot, and sent in chunks. A body that cannot be sent
whole ends without its last chunk. At most 4 answers of `outcomes.csv` are sent at once by one server, and one more gets 503 with
`Retry-After`.

**Why:** With one writer, both clients give the same file. A run can have millions of simulations, which do not fit in
memory. The snapshot and its connection of the pool, of 10, are taken until the client has received the body, so without
a limit slow clients could leave none for the other requests. A run deleted while it is sent gives the whole file.

**Alternatives rejected:** A connection for each page, because the pages could then come from different states. A file in
the server that is downloaded when it is ready, because it would have to be kept and removed.

---

## D013. Groups by the Market at the Start

**Decision:** A run saves the CAPE and the distance from the peak of each cohort when it is created. A question
for its results or highest rates gives its own conditions on them, and the service calculates the figures of the
chosen cohorts from the outcomes, without saving them. A database of version 2 is upgraded when it is opened.

**Why:** The limits belong to the question: a CAPE of exactly 20 is high in one article and low in another
(D054 of `fbf-core`), so the service has no named groups. Upgrading only adds two columns, and keeps the saved
runs, which cost time to run again; those runs have no states, and answer only for all their cohorts. There
are too many possible groups to save them all, and one takes seconds at most: on 2027-01-01, with 6,573,420
simulations, 1.6 s for 416 cohorts and 6.2 s for all 1,739, with the database in memory. Comparisons are of
`Decimal`, in the service, so a value at a limit is not moved by `float`.

**Alternatives rejected:** Named groups, and saving the figures of each group. Calculating the states when a
group is asked, which needs the data and the version of Core with which the run was created.

---

## D014. The Service Reads the Studies

**Decision:** The clients do not interpret studies. They turn a study file into JSON and send it to
`POST /definitions`, which gives back the definition that `/estimates` and `/runs` take, and the study as
Core understood it. `GET /runs/{uuid}/study` gives the study of a run. The decimal settings of Core are
texts in these answers, as money is in the others ([README](../README.md#studies)). Only the service has the list
of the rates of a search ([D006](#d006-a-rate-search-is-a-study)).

**Why:** A client with its own Core could read a study differently from the Core that runs it, and had to
install NumPy and Numba, which it did not use. A client needs what Core understood before it runs
anything, to show, edit, and export a study.

**Alternative rejected:** `/runs` and `/estimates` taking a study or a definition. Their body is the
definition text as it is, and the hash of its canonical form identifies the study; two kinds of body would
need a rule to tell them apart, and a client would still need another route to read a study without running it.

**Consequences:** Loading a study needs the service running, but neither its database nor its data.

**Tests:** `tests/integration/test_definitions.py`.
