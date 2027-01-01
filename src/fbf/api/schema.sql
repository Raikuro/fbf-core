-- Schema of the fbf-api database. Increase the version in database.py when it changes.

CREATE TABLE schema_version (
    version integer NOT NULL
);

CREATE TABLE studies (
    definition_hash text PRIMARY KEY,
    name            text NOT NULL,
    definition      text NOT NULL
);

CREATE TABLE data_files (
    sha256  text PRIMARY KEY,
    content bytea NOT NULL
);

CREATE TABLE runs (
    -- Internal and small, because each outcome holds it. It is also the order of arrival.
    id              integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uuid            uuid NOT NULL UNIQUE,
    definition_hash text NOT NULL REFERENCES studies,
    data_hash       text NOT NULL,
    core_version    text NOT NULL,
    currency        text NOT NULL,
    cohort_dates    date[] NOT NULL,
    configurations  json NOT NULL,
    units           integer NOT NULL,
    run_bytes       bigint NOT NULL,
    batch_units     integer NOT NULL,
    worker_bytes    bigint NOT NULL,
    workers         integer NOT NULL,
    state           text NOT NULL DEFAULT 'queued' CHECK (
        state IN ('queued', 'running', 'paused', 'completed', 'failed', 'cancelled')
    ),
    error           text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    started_at      timestamptz,
    finished_at     timestamptz,
    -- The state of the market at the start of each cohort, in the order of cohort_dates. Both are
    -- NULL in a run saved without them, and a CAPE is NULL in a month that has none.
    start_capes     numeric[],
    start_drawdowns numeric[],
    -- The code of Core that created the run (D057). NULL in a run saved without it.
    core_source_hash text
);

CREATE INDEX runs_unfinished ON runs (id) WHERE state IN ('queued', 'running', 'paused');

CREATE TABLE batches (
    run_id       integer NOT NULL REFERENCES runs,
    batch_index  integer NOT NULL,
    first_cohort smallint NOT NULL,
    end_cohort   smallint NOT NULL,  -- not included
    state        text NOT NULL DEFAULT 'queued' CHECK (
        state IN ('queued', 'running', 'completed', 'failed')
    ),
    -- Claims that ended because the worker died, since the run was created or resumed.
    deaths       smallint NOT NULL DEFAULT 0,
    worker       uuid,  -- the process that runs it
    token        uuid,  -- new in each claim
    error        text,
    PRIMARY KEY (run_id, batch_index),
    CHECK ((state = 'running') = (token IS NOT NULL)),
    CHECK ((state = 'running') = (worker IS NOT NULL))
);

-- One row for each simulation, so the columns are ordered to avoid padding. There is no foreign
-- key: rows are written only by queue.save_batch, which locks the run.
CREATE TABLE outcomes (
    max_drawdown        double precision,
    run_id              integer NOT NULL,
    configuration_index integer NOT NULL,
    cohort_index        smallint NOT NULL,
    months_simulated    smallint NOT NULL,
    failure_month       smallint,
    success             boolean NOT NULL,
    final_wealth        numeric NOT NULL,
    failure_state       text,
    PRIMARY KEY (run_id, configuration_index, cohort_index)
);

-- Figures of each configuration of a completed run, calculated once from its outcomes (D057). The
-- sums are kept, and not the means, so that the means are divided in one place.
CREATE TABLE summaries (
    run_id              integer NOT NULL REFERENCES runs,
    configuration_index integer NOT NULL,
    simulations         integer NOT NULL,
    successes           integer NOT NULL,
    lowest_wealth       numeric NOT NULL,
    median_wealth       numeric NOT NULL,
    wealth_sum          numeric NOT NULL,
    highest_wealth      numeric NOT NULL,
    worst_drawdown      double precision,
    drawdown_sum        numeric,
    drawdown_count      integer NOT NULL,
    PRIMARY KEY (run_id, configuration_index)
);
