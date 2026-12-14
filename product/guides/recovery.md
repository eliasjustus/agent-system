# Recovery

Record failed or inconclusive evidence, case, owner, candidate, command, expected and
actual results and next step. Distinguish defects, bad checks, environment failures,
unclear intent and unknowns. Compare via launcher baseline or shared clone inside
$TMPDIR. Never stash or revert. Retry suspected warm checkout failures with
`--clean-checkout`. Keep both results.

Builder owns progress. Verifier judges check validity. Correct checks only when contradicted
by the settled case, real interface or proved fixture error. Document why, retain original
failure and preserve detection where possible.

Group findings by cause. Include neighboring cases. Return to baseline where proven
adequate. Send latest failure output, last verifier report and checks. Follow recheck rules.

Before launch or resume reconcile attempts. Use exceptions only when entry, guides, contracts and brief agree.
Two verifications maximum per candidate. Preserve the best version.
Track causes and attempts across restarts, renaming, folders and routes in one results
folder per part.

From the second failed verification onward, continue repairs only on a distinct newly
reproduced cause with independent evidence clearing earlier failures, concrete progress
and a safe in-scope fix. Otherwise redesign or narrow once for the unresolved failures.
Disclose why. Retain unmet cases. Stop on recurrence after redesign or narrowing,
cycles, stalled progress or unclear authority. Report blockers or deliver only verified
scope. Ask before changing direction or adding substantial load.

Justify environment, contention or flaky retries separately. They count as attempts,
not failed verdicts. Inconclusive never passes.
Before every third or later counted launch, including after interruptions, write a fresh
nonempty `round-decision.md` in the results directory after the newest counted result.
Give the reason and supporting evidence. Apply manually too. Close findings only with
recheck or refutation evidence.
