# 055 - Check Every Statement of the Documents

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-31
- **Related:** 054, `fbf-api` D010

## Motivation

Card 046 compared the documents with the code on 2026-12-31 and closed, but the first paragraph of `README.md` was still false:
Core does not work without third-party packages (053). The review followed the installation with the `numba` extra, so it never
tried the sentence. Its method failed, not only one sentence, so repeating it would leave errors again.

## Proposal

Do it after the code review and its approved changes, and after the decision on Docker, so that it is done once.

- **Extract, then check.** List each statement that can be false, with its file and line. Give each one a proof: a command that was
  run, or the line of code. "Read and looks right" is not a proof.
- **Try the negative.** For "optional", "never", "only", "without", and "zero", try the case that would break it.
- **Check across documents.** The same fact in two places becomes one text and a link.
- **Two independent reviewers,** from different vendors, for `README.md`, `ARCHITECTURE.md`, and `AGENTS.md` of each repository.
  Neither sees the conclusions of the other.
- **Turn what can be checked into tests** of the behaviour, not of the wording: `AGENTS.md` forbids tests of the wording.
- **Check that it can be understood.** A reader who does not know the project must learn from each `README.md` what the
  program is and how it talks to the others: `fbf-core` is a Python library, and `fbf-api` an HTTP service that imports it.

Known imprecise statements in `README.md` of Core: "withdrawal-rate search" only chooses among rates already simulated, and
"the research workflows of the articles" are public only for Part 3.

## Risks

- The list of statements is long. It is working material, so it does not enter the repository.

## Acceptance criteria

- [x] Every document of the five repositories has its list, and each statement has a proof or was corrected
- [x] Each negative or absolute statement was tried
- [x] Every command and example was run in a new environment
- [x] A final sample of 30 statements, chosen at random and checked by someone else, has no error. If it has one, that document
      is reviewed again

## Resolution

Done on 2027-01-01. About 1,050 rows of statements of the five repositories have a proof, or were corrected, or say why they cannot be
checked. The eight articles were read with their images: no published value was copied wrongly. GitHub Copilot, from another vendor,
reviewed `README.md`, `ARCHITECTURE.md`, and `AGENTS.md` of each repository with code, and found about ten false statements that the
first review had passed. In the sample of 30, one sentence of `docs/DECISIONS.md` of `fbf-api` was ambiguous. That document was reviewed
again, and four more sentences were corrected. What cannot be checked is mostly past measurements and the reasons of old choices. The
commands ran on Python 3.14, and those of `fbf-cli` and `fbf-ui` also on 3.13.
