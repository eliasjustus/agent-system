# {{TITLE}}

<!-- task {{TASK_ID}} · project {{PROJECT}} · created {{DATE}} -->

## Current view

<!-- 150 words maximum. Update owner, blocker and state in place. -->
- Request: "{{REQUEST}}" ({{DATE}}, from the user)
- State: active  <!-- active | awaiting verdict | paused: <reason>; resume when <condition> | closed: <signed off by the request | accepted | abandoned | superseded by <id>> -->
- Depth: undecided  <!-- above | below, with the harm below -->
- Owner: <session, date>
- Estimate: <time range>; started <UTC time from date -u>
- Plan: <observable outcome, user constraints, assumptions to test>
- Now:
- Next:
- Open for user: nothing

<!-- Below the floor, the depth answer, contract, proof and verdict may be one short paragraph each
instead of these sections. A discussion or analysis keeps only the current view, Decisions and Log. -->

## Depth

Worst plausible harm: <what, and the file or behavior that decides it>

## Contract (below the floor; delete above)

Outcome: ... Boundary and exclusions: ... Design: ... Escalate if: ...

| ID | Kind | Check | Evidence |
| --- | --- | --- | --- |
| C1 | deliver | ... | pending |

## Scenarios (above the floor; delete below)

Settled: pending  <!-- date; date the user was told; any reply word for word -->

| ID | Kind | Scenario | Evidence |
| --- | --- | --- | --- |
| S1 | deliver | ... | pending |
| P1 | must not break | ... | pending |

## Decisions

<!-- Date design choices and alternatives with reasons, user decisions verbatim, depth changes and
challenger cases adopted or rejected. -->

## Assignments

<!-- One line each: role, model, brief file, result file. -->

## Deliveries

<!-- One block per delivery; never rewrite an earlier one. -->
### Delivery 1, {{DATE}}

- Candidate: <commit verified>, pull request: <link>
- Scenarios: <ID: pass | fail | unverified: reason>, ...
- Caught before delivery: <defects the challenger, verifier or reviewer found, one line each, or none>
- Limits:
- Cost: estimate <range>, actual <time>; delivered <UTC time>; size <changed lines, PRs, sessions>
- Verdict: signed off by the request  <!-- or, where you asked: pending, then the user's words and date -->

## Log

<!-- Dated events a successor needs, not narration. -->
