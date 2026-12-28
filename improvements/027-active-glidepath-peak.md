# 027 - Use the Peak of the Articles in Active Glidepaths

- **Status:** proposed
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** improvement 010; [methodology](../docs/ERN_METHODOLOGY.md#active-glidepath-ath)

## Motivation
An active glidepath buys equity only while the index is below its peak. We use the real index
and its peak since 1871. The tables of Parts 19 and 20 fit another rule much better: the
**nominal** index, and its peak **since the retirement**. With data to 2017-07:

| Rule for the peak | Equal | One unit away | Further | Values |
|---|---:|---:|---:|---:|
| Real, since 1871 (ours) | 182 | 175 | 273 | 630 |
| Nominal, since the retirement | 402 | 150 | 78 | 630 |

With the second rule, active glidepaths agree as well as the passive ones, which have no peak.
The author wrote in 2025 that the peak is adjusted for inflation, but the tables are of 2017.

## Proposal
Use the nominal index and the peak since the retirement for active glidepaths. Part 52 keeps
the real index, which its own evidence supports. Update the methodology and repeat the study of
residual differences of Parts 19 and 20.

## Risks
- It changes the result of every active glidepath.
- The project has no nominal index among its production inputs. It must be added, or
  calculated from the real returns and the CPI, and the difference measured.

## Tests
- Active glidepaths against the published tables, with the limits used for the passive ones.
- A path whose real and nominal peaks differ.

## Acceptance criteria
- [ ] Active glidepaths agree with the articles as well as passive ones
- [ ] Part 52 does not change
- [ ] Automated test
