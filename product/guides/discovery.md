# Discovery

Trace the outcome through real use, including stored state and displaced behavior.
Reproduce reported failures on the real path where feasible. Test the assumption most
likely to still fail the user even if checks pass.

**Delivery** favors the smallest adequate change. Prefer existing code, standard libraries
and installed dependencies. For **Exploration**, set an ambitious
reference the user can experience. For **Advancement**, reproduce the strongest result first.
In both, get a working version early, compare successive attempts under similar conditions
and challenge the weakest point with an unfamiliar case. Preserve a runnable best before
risks. Try promising alternatives, useful tools and unexpected in-scope leads. Rethink losing
designs. Honor time commitments, then stop when answered or further gains cease to justify cost.

Apply entry depth. Raise it when risks emerge, covering existing changes too. Lower only
with independent confirmation. Keep settled scenarios.

Above the floor draft deliver and preservation cases (only known working behavior).
Include implied callers, defaults, changes, restart, recovery and removal. Run both challenger
passes. Record material scope decisions and reasons. Never weaken a case to pass.
Tell the user the outcome, consequential choices and estimate. Continue unless blocked.
