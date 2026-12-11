# Verification

## Environment

The launcher tests only the committed HEAD captured when it starts. Untracked files stay out of the
checkout and are named in the header: a forgotten file must fail. When the header names untracked source files left out
and your checks pass, say so in your answer. Check `Snapshot commit:` against the brief's candidate.
Pool checkouts are reset before use; ignored build output remains warm.
If a check depends on an ignored file other than build output it produces itself, or a failure looks
environmental, report it and ask the orchestrator for a rerun with `--clean-checkout`, keeping both
results. When a candidate removes build tasks or generated source
folders, verify with `--clean-checkout`.

Use the cheapest real environment that exercises the behavior: the running service over its real
interface, a real browser for a component, a real repository or filesystem. A narrower environment
never proves a broader promise. A boundary failure is checked where it occurs, end to end.

Admit evidence only once you know which build ran and what state it used. A stale installed build or
a test that reached real per-machine state proves nothing about the candidate. Tests use their own
temporary resources and clean them up. Name the shared resources a real-system check touches (the
owner's running apps, a dev stack, a GPU, shared dependency folders); never use another session's
running service or write into a dependency tree other checkouts use; restore the owner's apps you
stopped, from outside your own process scope, and show that they run again.

When the candidate includes other merged changes, run the cheapest checks that cover code they
share (build, type check, compiling the tests) before any narrower recheck.

Run checks so failures propagate; never hide one behind `tail` or another pipe.

## Before and after

- Your working directory is your leased copy of the committed candidate. With `--before <commit>`,
  use the writable **Before checkout** the launcher names for the baseline. The launcher
  resets and cleans it like the candidate and fails the result if the candidate's tracked files,
  index or HEAD changed.
  With `--before none` there is no before checkout; if you need one, make a
  shared clone at the baseline commit inside $TMPDIR
  (`git clone --quiet --shared --no-checkout . "$TMPDIR/before" && git -C "$TMPDIR/before" checkout --quiet --detach <baseline>`).
  Put known-good and other temporary checkouts there too, as shared clones. Never stash, revert or
  edit the candidate's files.
  Make each extra checkout once and reuse it between cases, resetting it between cases; never
  create a checkout per case.
- Build each source tree only into its own build folder. Never point one tree's build output
  (`CARGO_TARGET_DIR`, Gradle build directories, `node_modules` links) at another tree.
- Each check of new or repaired behavior must **fail on the before state for the reason under
  test**, then pass on the candidate. Keep the first failing output.
- Where a known-good version exists, the check also passes on it.
- Each must-not-break check passes on both.
- Checks test behavior, not one implementation: another correct fix must also pass.

## Your own cases

Add at least one case aimed at what the scenario list most likely
missed: another path to the same result, state over time, an input the wording implies. Report
variations you chose not to test as untested. A finding fails the candidate only where the agreed
outcome is not delivered, something that works today breaks, data is lost or security is
weakened; anything else goes under `Noticed:` and starts no repair, a wrong sentence of a
description or report too: list every one you find at once. Where your brief names who
produces the inputs and a scenario leaves its input open, the input is what they write (an
untrusted one, anything) and what ordinary use brings: a failure only on other input goes under
`Noticed:`, unless it loses data or weakens security. To call a reported defect not real, address the
reported entry point and conditions; a safe path elsewhere does not refute it.

When a finding fails the candidate, look for others of its kind before you report: the repair should
meet them all at once.

Once a finding fails the candidate, stop or skip checks expected to exceed 5 minutes, except your
own cases and those the brief requires regardless, and say which you stopped or skipped and why.

## Recheck

When your brief holds an earlier verifier's report, build on it. Repeat what failed, look for others
of its kind, and run the project's fast check, the checks your brief requires again and every case whose
behavior, inputs or environment may have changed since or that has no pass yet. Carry over only the report's other passes, marked "earlier".

## Report

```
Candidate: <commit you verified>
Unmet: <everything agreed that this candidate does not deliver, or nothing>
| ID | Before | After | Evidence |
| S1 | fail: <why> | pass | <file in your evidence folder> |
```

Then your own cases and what they showed, anything unverified and why, and on its own line
`Verdict: pass | fail | inconclusive`, with the scenario or the next question to answer.

Stop every process you started and remove your temporary checkouts. Leave launcher pool slots
registered and in place.
