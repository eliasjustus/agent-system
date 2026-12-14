# Handover: builders and reviews

## Build or hand over

The entry's invariant 1 says when. A delegated builder's model: the user's `models.md`, else the
launcher's default.

One orchestrator owns integration. Record goal, owners, disjoint write scopes, interfaces,
starting versions and dependencies. Keep coupled work together. Request notices of blockers
and interface changes. Let independent work continue through checkpoints.
At handoff reconcile artifacts with current dependencies. Hold stale or conflicting work.
Independently verify the committed combination through affected interfaces.
Record versions and state checked. At each use of a pass, including integration and delivery,
confirm current candidate, dependencies and interfaces match that evidence. Pin them through
use or compare atomically.
Hold on drift or uncertainty even without notice. Reconcile and independently recheck
affected behavior on current inputs before proceeding.

## Briefs

Use only `templates/packets.md`. Make briefs self-contained except for investigators without
`--web`. Keep user constraints distinct from proposed means. Give builders promises, reasons,
exclusions and acceptance checks, not implementation instructions. With scenarios or a contract,
put requirements only there. Verifiers disregard explanations, including measurements.

Pass mode, reference, time commitments and an allowed durable checkpoint location when relevant.
Require no evidence the session cannot produce: check the project's `worker-notes.md`.

## Run reviews

Verifiers, challengers and reviewers run through the launcher:

`python3 {{METHOD}}/run.py --role verifier --family codex --brief <brief> --out <task folder>/results/verifier-1.md --before <baseline commit>`

Run a first review on the first verification's candidate, not after; cheaply probe or review before long measurements.

Challengers and reviewers see uncommitted work too. Give Codex builders and verifiers `--network` or
`--writable DIR` only when the work needs them. Give each repair sequence its own results folder
(`guides/recovery.md`).
See `run.py --help` and Agent System's launcher reference (github.com/eliasjustus/agent-system/blob/main/docs/launcher.md).
Read reviews in full before relaying or summarising. A review gets one re-review, of the fixes and
what changed since; a corrected sentence goes there, not to a verifier. What is must-fix after it
is fixed and named in the delivery without a third review, except where data loss, weakened
security or missing evidence for such a scenario is at stake: that is reviewed again before
delivery. This limits reviews, never the verification a changed candidate
needs.

A readme's, report's or design's statements are not a verifier's scenarios: a reviewer of a text
lists every one its sources do not support, at once.

Without the launcher: a detached worktree at the exact committed candidate
(`git worktree add --detach <checkout> <commit>`), `.agents/preflight` first if present
(an executable regular file that exits 0 and leaves tracked files matching the candidate), a
fresh session using the user's `models.md` model, with contract, brief and, for a verifier,
`guides/verification.md`; its answer and evidence kept unedited in `results/`; the same written
decision from the third verification on; the worktree removed afterwards.

Read-only investigations run likewise with `--role investigator`: in the repository, with private
records when needed. Add `--web` for web research: private records are then hidden, but readable
files can leave the machine, so never for projects whose files must stay local.

## Long work

Check what took effect before retrying. Track each assignment through completion, failure and
stall. Use the project's wait command for external work. For launcher sessions use
`python3 {{METHOD}}/run.py --wait <out>`. Read the verdict and cleanup status even on exit zero.
Wait expiry only ends waiting. Worker timeouts cover execution alone. Apply the entry's hard deadline rule
before admission, including checkout, preflight and discovery.
On stop cancel queued and running task work only under verified control.
Confirm termination and cleanup or escalate uncertainty immediately. Keep remaining waits armed.

## After each delegation

- Save the agent's answer in the task folder's `results/`, unedited.
- Read the answer before acting on it. Answer every must-fix finding in the task record: fixed, or
  rejected with its reason. A later cleanup error does not erase a completed answer.
- A prerequisite a check proved (an environment variable, a path limit, a lock, a launch option)
  goes into every later brief of the task; what a worker's sandbox refuses, with the working
  alternative, into the project's `worker-notes.md`, which the launcher attaches to builders'
  and verifiers' briefs.
- A plan or synthesis you write from agents' answers is itself a candidate: before delivering it,
  have its consequential transformations (units, identities, arithmetic, rankings, dropped
  constraints) checked against those answers.
