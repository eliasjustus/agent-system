# Delegation and integration

One owner tracks goals, assignments, disjoint write scopes, interfaces, versions and dependencies.
Keep coupled work together. Request blocker
and interface-change notices. Reconcile actual artifacts at handoff. Independently verify the
committed combination through affected interfaces.

Record versions and state checked. At every use of a pass, including integration and delivery,
confirm current candidate, dependencies and interfaces match. Pin through use or compare atomically.
Hold on drift or uncertainty even without notice. Reconcile and independently recheck affected behavior.

Use `templates/packets.md` and role contracts. Consult `worker-notes.md`.
With scenarios or a contract put requirements only there. Make briefs self-contained except
local investigations. Keep constraints distinct from proposed means.

Run independent challengers, verifiers and reviewers in fresh sessions without author context:

`python3 {{METHOD}}/run.py --role verifier --family codex --brief <brief> --out <sequence>/verifier-1.md --before <baseline>`

Separate repair sequences into private results folders. Codex challengers and reviewers read Git
snapshots including uncommitted changes. Grant network or extra writes only as needed.
Investigators read only. Web investigation (`--web`) hides private records but readable files
may leave the machine. Never use where files must stay local.

Follow `guides/recovery.md` before verification. Reconcile legacy attempts before switching
routes. Block until all attempts count under both routes.
For manual verification exclusively `flock` the launcher's results directory while
checking limits and atomically persisting a unique `manual-N.md` there before launch.
Write `Role: verifier` then `Start UTC: <timestamp>` on separate lines then a blank line.
Count interrupted attempts. Append the unedited answer.

Use equivalent isolation, detached exact commit, role model, contract, brief and
verification guide. Run executable regular `.agents/preflight` first if present.
Require success and unchanged tracked files. Retain evidence and remove checkout.

Apply deadline rules before admission including checkout, preflight and discovery.
Worker timeouts cover execution alone. Wait expiry only ends waiting.
Track assignments with `python3 {{METHOD}}/run.py --wait <out>` or equivalent.
On stop cancel only verified work under your control. Confirm termination and cleanup or
escalate immediately. Check effects before retrying. Keep unedited answers. Read them and cleanup status regardless of exit. Pass proved prerequisites forward. Record sandbox limits and working alternatives in worker notes.

Review alongside first verification. A reviewer of a text checks all claims against sources.
Resolve every must-fix with evidence. After one re-review fix and disclose remaining required
changes without third review, except security, data loss or missing proof thereof require
further review. Reverify changed candidates. Independently check consequential transformations
when synthesizing others' answers.
