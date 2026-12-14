# Takeover and pausing

## Taking over a task

1. Recover authority, time terms and stop conditions from the request and current view, including older records.
   Immediately check queued and running work against any original cutoff. Verify ownership,
   live identity and cutoff with the host. Preserve authorized open-ended work. Cancel through
   the authorized route on a stop, expiry or unenforceable hard deadline. Confirm termination
   and cleanup. Restore waits for continuing work. If identity or control is uncertain,
   immediately alert the controlling owner or user and hold dependent work.
   Never signal guessed processes or assume termination.
2. Read finished answers. Check the outcome against the user's words. Compare the record
   with `git status`, branch, candidate, best version and dependencies.
   Recover mode and count the union of productive UTC intervals. Mark gaps unknown.
3. Record discrepancies, resolutions and dated ownership. A note alone transfers nothing.
   Keep rejected hypotheses and open findings.

## Pausing or stopping

Before stopping, bring the current view up to date so a stranger could continue: what is done, pointers to
what is running, what is next and what would let it resume. Create temporary checkouts as shared clones
that write nothing into the source repository, inside your session's temporary folder
($TMPDIR in sessions the launcher starts). Remove them before stopping, after keeping anything
unique, and stop the processes you started. Leave launcher pool slots registered and in place.
Treat interrupted checks as not run.
