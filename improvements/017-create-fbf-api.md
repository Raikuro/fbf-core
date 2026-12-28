# 017 - Create fbf-api to Run Studies in the Background

- **Status:** approved
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** improvements 014 to 016, 018; fbf-cli improvement 008; fbf-ui improvements 006 and 007

## Motivation
The CLI and the UI each have their own code to run and store a study, with separate
databases. Neither can resume: an interrupted run is lost.

Entering data should be synchronous, and running the study asynchronous.

## Proposal
Create a repository, `fbf-api`, between Core and its consumers:

1. A request validates the study, estimates its memory, and returns a run UUID at once.
2. The run is divided into cohort batches in a queue. The user sees only the run UUID.
3. Permanent workers take batches and save each one when it ends.
4. If a worker dies, its batch returns to the queue. Resuming runs only the missing batches.
5. Requests exist to list runs, read the state of a UUID, cancel, resume, and read results.

Workers have a hard memory limit, and the number of workers follows from the estimate.

Run states: `queued`, `running`, `paused`, `completed`, `failed`, `cancelled`.

## Risks
- A fourth repository and a background service make installation harder.
- A repeated batch must not duplicate results: saving a batch must be idempotent.
- If the service is reachable from other computers, it needs authentication. Listen only on the local computer at first.

## Tests
- Integration: stop a worker in the middle of a run, resume, and compare with an uninterrupted run.
- Integration: cancel, failed batch, and a study that exceeds the memory limit.

## Acceptance criteria
- [ ] A request returns a UUID without waiting for the run
- [ ] The state of any UUID can be read at any time, also after it ends, fails, or is
      cancelled, and after a restart of the service
- [ ] An interrupted run resumes without repeating completed batches
- [ ] A resumed run gives the same result as an uninterrupted one
- [ ] Decision recorded

## Notes
Move this card and 018 to `fbf-api` when the repository exists. Creating it needs the
owner's approval.

Decided by the owner on 2026-12-28:

- The API is the only entry point. The CLI and the UI never run a study themselves.
- A request always returns the UUID at once. Waiting is not an option of the API or of its
  clients: they ask for the state.
- No Airflow for now. It needs at least 4 GB and several services, and suits scheduled work
  or several computers.
- No Redis for now. Progress is a few writes for each batch, which the database can hold.
