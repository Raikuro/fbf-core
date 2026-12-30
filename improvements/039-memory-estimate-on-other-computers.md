# 039 - Memory Estimate Too Low on Other Computers

- **Status:** done
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-30
- **Related:** D046

## Motivation
On the computers of GitHub, 7 of the 16 cases of `test_measured_batch_is_within_its_memory_estimate` fail, so the CI of this
repository does not pass. The peak is above the estimate by 2 to 7 %:

| Case | Estimated MiB | Measured in CI | Measured on the owner's computer |
|---|---:|---:|---:|
| Part 42, 20,000 simulations | 233 | 249 | 208 |
| Part 49, 10,000 simulations | 255 | 269 | 226 |
| Part 52, 10,000 simulations | 326 | 332 | 291 |

The difference between the computers is about 41 MiB in every case, so it is in the fixed part of the process and not in
the cost of each cohort. `fbf-api` divides its memory limit with this estimate, so a worker could go above its share.

## What is known
- The versions of NumPy, Numba, and llvmlite are the same. The Python version is not the cause: 3.13 passes in
  Docker on the owner's computer.
- It is not `np.dot`: the peak is the same without it.

## Proposal
Measure in CI the memory after each phase: the interpreter, the imports, the data, and the compilation of the kernels. Then
either remove the cause, or raise `_BASE_BYTES` to cover it.

## Risks
A higher fixed part gives fewer workers on small computers.

## Acceptance criteria
- [x] The cause of the 41 MiB is known
- [x] The CI of this repository passes
- [x] The table of D046 is updated if a cost changes

## Resolution
The kernel and the file system decide how much of `libllvmlite.so` stays resident: 108 MiB in CI and 70 on the owner's
computer, from the import on. Anonymous memory is equal. `_BASE_BYTES` grew from 160 to 200 MiB, and the measuring tool always
starts without compiled kernels. See D046.
