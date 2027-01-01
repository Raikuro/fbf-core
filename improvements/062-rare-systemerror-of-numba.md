# 062 - A Rare SystemError When a Numba Kernel Receives a Tuple

- **Status:** discarded on 2027-01-01 by the owner: it has not happened again. D053 says what to do if it returns
- **Version:** unassigned
- **Priority:** low
- **Created:** 2027-01-01
- **Related:** D053

## Motivation

On 2027-01-01, `test_supported_generic_families_execute` of `tests/unit/execution/test_fast_backend_strictness.py` failed once for the
buy-and-hold policy, and passed in the retry. The call of `_simulate_spending` in `numba_executor.py` raised
`SystemError: ../Python-3.14.10/Objects/tupleobject.c:107: bad argument to internal function`, with Numba 0.68.1. The run fails
with an error and gives no wrong figure.

It did not repeat in 138 runs of the file with the compiled kernels, in 61 with an empty cache, or in 68 million direct calls,
of which every result was equal. The cause is not known. Only the calls with buy and hold or with a loan pass a tuple to a kernel. A possible cause,
not confirmed, is how Numba 0.68 reads a tuple under Python 3.14.

## If it happens again

The gate prints `FLAKY` for a file that passed in the retry. Before another run, which deletes the logs, copy
`build/test-logs/*.first.log`. If it has this `SystemError`, write here the date, the test, the policy, and the versions of
Python and Numba, and tell the owner. A run of the service that fails with it counts too.

## Proposal

Look for it in the issues of Numba. If it returns, pass those values as separate arguments, or as arrays, and measure the time. Correctness goes before speed ([design](../docs/DESIGN.md#priority-hierarchy)):
choose the fastest form that does not fail, whatever it costs.

## Risks

- D053 rejects other forms of the call because each costs time. If this error returns, that reason is not enough to keep the tuples:
  change D053 too.

## Acceptance criteria

- [ ] The cause is known, or the kernels receive no tuple, and the time that it costs is measured and written in D053
