# 054 - Review What to Join and What to Keep Abstract

- **Status:** approved
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-31
- **Related:** 053, 055, D053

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

D053 already rejected joining the two engines, splitting the package, and splitting functions only for their size. Do not
propose them again without new evidence.

The result is a list of findings, not one large change. Each confirmed finding becomes its own card, and the owner chooses.
The agent that reviews a module is not the one that wrote it, and works from the code without the earlier conclusions; the
coordinator then compares the findings with D053.

## Risks

- Joining code that is equal today by chance, and changes for different reasons.
- Any change of a digit needs approval (D007).

## Acceptance criteria

- [ ] Every module of the four repositories appears in the review, with its answer
- [ ] Each finding has the files, the lines, and what a change would save
- [ ] Each confirmed finding has a card, and each rejected one that could return has a decision
- [ ] The cycle between `study` and `execution` is removed or justified
