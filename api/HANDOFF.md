# Handoff

Where things stand now. The coordinator rewrites this file at the end of each block and always before
stopping. It holds one current state, not a log: Git keeps earlier ones.

- **Done last:** every statement of the documents was checked (card 055 of `fbf-core`), and the service reads the studies for
  its clients (D014).
- **In progress:** nothing.
- **Waiting for the owner:** nothing. Whether to join this repository with `fbf-core` is in the handoff of `fbf-core`.
- **Next step:** nothing approved. The order of work of the repositories is in
  `../fbf-core/docs/ROADMAP.md`.

## Known test failures

None.

## Environment notes

- On the owner's computer `.env` puts the database in a directory of the SATA SSD (D009). It is empty, and stopped.
- The full gate takes about 40 seconds with `tools/check.sh -j 4`. It last passed on 2026-12-31.
- On the owner's computer a VPN takes the route to the ports that Docker publishes. This is why PostgreSQL uses
  the network of the computer and listens on 127.0.0.1.
- The version of Core does not change during development, so a run does not notice a change in its code. The
  comparison of outcomes in a trajectory does (D002). After changing Core, do not resume a run: run the study again.
- The `.venv` uses Python 3.14, while CI uses 3.13 and runs only for releases.
