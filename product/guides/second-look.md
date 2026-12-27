# Second look

The work is committed and you say it is done. Before an independent check gets it, look for what that check would find.
Your report and your own tests don't count as proof here. Do the four steps below by running things, not by thinking
about them, then repair what you find and run the affected checks again.
Whoever built the work does this, in the same session where possible: the owner sends a builder that has returned these
steps, gets its account back and commits the repairs.

1. **Lost.** Build the version from before your change beside yours. Run at least 20 varied real inputs or actions that worked there through both versions, above all ones near the edge of what you changed and ones your new rules might catch by mistake. Whatever worked before and is now refused, slower, different or gone is a fault, unless the assignment asks for exactly that. "Safer this way" is no excuse: find a rule that keeps both.
2. **Every way in.** Write down each "never", "always", "every" and "no" of the assignment. For each, search the code for all ways that reach it: every command, button, start, restart, background task, import, shutdown and older saved file. Try the promise on each way, not only on the one the assignment names.
3. **Order and time.** Do the new thing twice, twice at once, right after a restart, while something else is still going on, and with state left by an older version. Cancel or quit in the middle of it.
4. **Failure and strangers.** Make each thing it relies on fail midway: a helper program that hangs, ignores the end signal, leaves a child behind or answers without end; a file that is missing, full, cut off or not writable; no network. Give it the largest and the oddest input a stranger could send, in each dimension.

Skip a step only if nothing in the change can be reached by it, and say so. Say what you ran for each step, what it
found and what you repaired. The owner keeps that as `second-look.md` in the results folder of the coming check. The
launcher starts no first check without it. The verifier doesn't get it.
