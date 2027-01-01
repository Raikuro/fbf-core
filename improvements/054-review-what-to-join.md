# 054 - Review What to Join and What to Keep Abstract

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-31
- **Related:** D053, D055

## Motivation

The review of every module of the four repositories with code is done, and its approved cards are closed.
[D054](../docs/DECISIONS.md#d054-what-stays-repeated) has what stays repeated. The clients no longer use Core
([D055](../docs/DECISIONS.md#d055-only-the-service-uses-core)). One question of the owner (2026-12-31) is left: should `fbf-core` and
`fbf-api` share a repository?

## Proposal

Two packages in one repository. Only `fbf-api` uses Core, so a change that affects both would need one repository, and the tests of
Core would still run without Docker or PostgreSQL. One package for both is rejected in D055.

## Risks

- It changes the repositories in GitHub and is hard to undo, so it needs the owner's approval.

## Acceptance criteria

- [x] A decision says whether the clients use Core
- [x] A decision says whether Core and the service share a repository

## Resolution

The owner approved it on 2027-01-01. `fbf-api` is in `api/`, with its history (D055). The two clients test against it there.
