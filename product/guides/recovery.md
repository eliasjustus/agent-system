# Recovery

Keep failed or inconclusive evidence with case, owner, candidate, command, expectation,
actual result and next step. Establish what ran. Separate implementation defects from bad
checks, environment failures, unclear intent and unknowns. Compare via launcher baseline
or shared clone inside $TMPDIR. Never stash or revert. Retry suspected environmental
failures from warm checkouts with `--clean-checkout`. Keep both results.

Builder owns progress. Verifier judges check validity. Correct checks only when contradicted
by the settled case, real interface or proved fixture error. Document why, retain original
failure and preserve detection where possible.

Group open findings by cause. Include neighboring cases before repair. Return to baseline
where proven adequate. Send latest failure output, last verifier report and checks.
Follow verification guide for recheck. Verify redesigns fully.

Two verifications per candidate. Second failed verification ends a sequence. Redesign or
narrow once, disclosing why and retaining unmet cases. After two ended sequences stop repairs.
Deliver verified scope or report blocker. Explain environmental, flaky or contention retries.
These aren't failed verdicts. For every third or later counted verification in a results
folder write a new nonempty `round-decision.md` after the newest counted result, including
interruptions. Explain redesign, narrowing or retry. Apply manually too. Close findings only with recheck or refutation evidence.
