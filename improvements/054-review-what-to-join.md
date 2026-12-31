# 054 - Review What to Join and What to Keep Abstract

- **Status:** in progress
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-31
- **Related:** 055, D053

## Motivation

The owner asked on 2026-12-31 for an intensive review of the code of the four repositories with code. Earlier reviews
covered part of it: the architecture (048), the kernels (050), and public code without use (051). They looked at chosen places, so this
one covers every module.

## Proposal

For each module, ask two questions and write the answer with evidence:

1. **Join:** is the same rule, conversion, or structure written in more than one place? Would a change need to edit all?
2. **Keep abstract:** does each class, protocol, layer, or parameter have more than one real use today? If not, remove it.

Look also between repositories. Places to start, which are not confirmed defects:

- `api_client.py` exists in `fbf-cli` (327 lines) and in `fbf-ui` (297), for the same service.
- Exports and comparisons exist in both clients.
- `study` imports an error class from `execution`, which imports `study`: a cycle for one class.
- Four executors now call one kernel. Check how much of their code is still different.
- `research/` has 5,300 lines, a quarter of the package, and only Part 3 is public. Check what a normal study already does.

One question is about the repositories (owner, 2026-12-31): should `fbf-core` and `fbf-api` be one? Today `fbf-cli` and `fbf-ui`
import Core too, to check a study, write its definition, and, in the CLI, rank strategies. Joined as one package, both would install
the server and the PostgreSQL driver. Evaluate in this order:

1. **Clients without Core.** The client reads the YAML and sends its content as JSON; `fbf-api` checks it, writes the definition, and
   ranks. The clients would no longer install NumPy and Numba. The form of `fbf-ui` uses Core to edit a study, and is the difficult part.
2. **One repository, two packages.** Only if the first is done, because `fbf-api` is then the only user of Core. One change
   would no longer need two repositories, and the tests of Core would still run without Docker or PostgreSQL.
3. **One package.** It adds nothing to the second, and loses the boundary that keeps the engine free of the database.

D053 already rejected joining the two engines, splitting the package, and splitting functions only for their size. Do not
propose them again without new evidence.

The result is a list of findings, not one large change. Each confirmed finding becomes its own card, and the owner chooses.
The agent that reviews a module is not the one that wrote it, and works from the code without the earlier conclusions; the
coordinator then compares the findings with D053.

## Risks

- Joining code that is equal today by chance, and changes for different reasons.
- Any change of a digit needs approval (D007).

## Acceptance criteria

- [x] Every module of the four repositories appears in the review, with its answer
- [x] Each finding has the files, the lines, and what a change would save
- [x] Each confirmed finding has a card, and each rejected one that could return has a decision
- [ ] A decision says whether the clients use Core, and whether Core and the service share a repository
- [x] The cycle between `study` and `execution` is removed or justified

## Notes

The review is done. Its findings are cards 056 to 059 here, `fbf-api` 014 and 015, `fbf-cli` 013, and `fbf-ui` 019 and 020, and D054 has those that
were rejected. The decision about the clients and the repositories waits for the owner: `fbf-api` 014 has the proposal.
