# 070 - Measure the Number of Workers Again

- **Status:** done on 2027-01-01: the default stays
- **Version:** unassigned
- **Priority:** low
- **Created:** 2027-01-01
- **Related:** D066, D009, D058, D065

## Motivation

D066 starts one worker for each core because, on 8 cores with two threads each, 16 workers saved about 1 second in
`ern_success_grid_2016` and used twice the memory. It concludes that the cores are the limit, and not the database.

Those times are from before final targets shared one simulation (D009). The engine now takes 81 s of processor time for that
study instead of 245, and the service still saves the same 6,573,420 rows. Writing them is a larger part of the run, so the
conclusion may no longer hold for studies with several targets. `ern_grid` has one target, and its times should not change.

## Proposal

1. Repeat the table of D066 with the service and its database: `ern_grid` and `ern_success_grid_2016`, with 8, 10, 12, and 16
   workers, and also 4 and 6, in case fewer are now enough. At least two runs of each, with nothing else running.
2. Measure the engine alone with 8 and 16 processes, as D066 did, to separate the processor from the database.
3. Write the new figures in D066. Propose another default to the owner only if the difference is clear in time or memory.

The times of the same study in D064 and D065 are also from before. Their conclusions compare disks and containers, so repeat
them only if this measurement shows that the database is now the limit.

## Risks

- It uses every core for some minutes, and needs Docker and the database. Ask the owner before running it.
- Use an empty database, and not the one of the owner.

## Tests

None new if the default stays. If it changes, those of the number of workers.

## Acceptance criteria

- [x] D066 has the new times and memory, with equal results in every run
- [x] D066 says whether the limit is the processor or the database
- [x] The default is confirmed, or the owner has decided another
