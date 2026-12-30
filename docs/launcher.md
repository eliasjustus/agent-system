# Launcher reference

What `run.py`, the optional launcher, does in every case: starting and waiting for sessions, what
each role may read and write, verifier checkouts, limits, storage, project worker notes, counting
sessions and environment variables. Installing, upgrading, removing a pool and what each launch
cleans up are in [setup.md](setup.md).

All roles need Linux with procfs and a filesystem supporting flock and open file
description locks. Waiting requires matching device and inode numbers in
file metadata and the kernel lock table. Do not rely on it where these differ.

The launcher clears inherited Git repository selectors such as
`GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE` and object-directory overrides, along
with attribute-source and pathspec overrides, before running Git or starting children.
It also removes Git's command-line configuration environment, including indexed
key/value pairs. User and system configuration paths
and author identity remain available. Run with the intended repository in `--repo`.

Write a bounded brief outside the repository, then run from the target project, for example:

```sh
python3 ~/.local/share/agent-method/run.py --role reviewer --family codex --brief /path/to/brief.md --out /path/to/results/reviewer.md
```

Roles are `builder`, `investigator`, `verifier`, `challenger` and `reviewer`; families are `claude`
and `codex`. Builders work in the project. Investigators work there read-only and may read private
records. Choose each role's model in your `models.md`. The optional `--author-family` and
`--same-family-reason` values are recorded in the result header.

Wait for launcher sessions from any session or later turn with
`python3 <method>/run.py --wait OUT [OUT ...] [--any] [--deadline-sec N]`.
It polls every two seconds, reports each ended session as
`<out>: <result>, exit <code>, <duration> s`, and exits 0 when all have ended,
regardless of their exit codes. `--any` exits 0 after the first completion and also
reports sessions still running. A finite nonnegative `--deadline-sec` limits the wait;
expiry reports sessions still running and exits 3. A held result lock means the session is still
running, even if the header already contains an answer, a refusal or an interruption.
Unlocked final headers are reported immediately, including older results without a cleanup line.
A finished archive is reported immediately even while a new launch holds the original path's
lock, including for results saved without a file suffix. An unlocked `Cleanup: pending` header
is reported with its saved result and exit code followed by `(cleanup unconfirmed)` after at
least three consecutive lock misses spanning at least six seconds. The same confirmation applies
to a running marker before it is reported as `killed`. Both running sessions and `killed` results
show `exit unknown`.
All inputs are validated before any report. Missing, nonregular, symlink or non-launcher
results are refused at start with exit 2. Waiting only reads files and Linux's
`/proc/locks`; it never locks, changes results, retries or relaunches a session.
Launchers mirror the result lock with an open file description lock on the same file.
This remains visible across PID namespaces until the last close. For a live launch
started by an older version, wait from the original PID namespace. A sandbox may
otherwise report it killed or finished early.
A launch refused before its role was known has no role in its result, and `--wait`
refuses that file (exit 2). The file itself and the launcher's stderr give the reason.

List a project's open tasks with `python3 <method>/run.py --open FOLDER`, where `FOLDER` is its private
folder. It reads `tasks/*/task.md`, takes every record with a line that starts `- State: active`,
`- State: awaiting` or `- State: paused`, and prints one line each, oldest first:
`<age> d  tasks/<id>/task.md: <state>`. The age in days comes from `created YYYY-MM-DD` in the
record's `<!-- task … -->` line, otherwise from a folder name like `t-20261208-name`. A record with
neither shows `?` and comes first. This is a prefix search for compatibility. Even `activeish`
matches. With several matches the first supplies the row.

Read stderr too. The same command points to records needing inspection, regardless of age.
Keep one line beginning `- State:` in each task record. Use `active`, `awaiting`, `paused`
with a resume condition, or `closed` with a verdict. A missing, empty, unfamiliar or repeated
field gets a notice, even when the record also produced a row. The open labels need one
space after the colon. For older completions the command also accepts `done`, `complete`,
`completed`, `delivered` and `finished`. Completion labels ignore case and surrounding spaces.
End the label with whitespace, a colon, comma, period, semicolon, opening parenthesis or end of line.

For example, two records may both say `running`. Read the latest entries and any associated
log for stops and changes of owner. Check actual work and authority before acting.
The listing cannot establish either. It inspects only the state fields in direct, non-hidden
task folders with a `task.md`. It cannot spot a stop written in prose or a missing task file.
Notices alone leave the exit status at zero. Read errors name the record on stderr and give
status 1. A missing `tasks` folder gives status 2.

Add a dated line to a record with `python3 <method>/run.py --log FILE TEXT`. It reads the clock itself
and appends `- YYYY-MM-DDTHH:MMZ TEXT` (UTC) as the last line, in one write, leaving everything else as it is.
Line breaks in the text become spaces. The file must exist and be a regular file, otherwise nothing
is written and the exit code is 2.

Every Codex role starts with plugins and connected apps disabled: apps can act in the user's
accounts, for example merge pull requests, although sign-ins are hidden. Challengers and reviewers
also start without skill instructions and discovered MCP servers. Discovery retries once after failure or timeout. If both attempts fail, discovery
process cleanup fails, or an enabled server's name cannot be written as a bare key
(ASCII letters, digits, `_` and `-`), the launcher refuses the session before starting the agent:
`Result: launch refused`, exit 2, with the reason and offending names in the header and stderr.
Discovery stderr stays in `.log`. Role contracts and the project's `AGENTS.md` still load. Codex builders,
verifiers and investigators keep the rest of the user's configuration, MCP servers included. Claude sessions use
a fixed tool list and no MCP servers.

Builders and verifiers wait for memory and IO room before leasing checkouts or starting agents,
polling every 10 seconds. Investigators, challengers and reviewers start without this wait.
Admission waits at most 1800 seconds (`AGENT_ADMISSION_MAX_WAIT`), then starts under pressure;
fluctuating readings do not reset the deadline. Missing or malformed readings are ignored, and
without any readings the session starts immediately. The header records `Admission: waited <s> s`,
`Admission: unavailable`, or `Admission: started under pressure after <s> s (<reading>)`.
Project build gates can run `python3 <method>/run.py --wait-for-room` with no other arguments:
it uses the same wait, prints one status line to stderr, and exits 0 even after the maximum wait
or when readings are unavailable. `--timeout` applies only to the agent session; admission and
server discovery (at most two attempts of 30 seconds each) happen before it.

The provisional thresholds below each have an `AGENT_ADMISSION_<NAME>` override. Waiting ends
when all available readings are below the pressure thresholds or at least the free-space limits.
Invalid overrides use the defaults; overrides must be finite nonnegative numbers.

| Name | Wait while |
| --- | --- |
| `MEMORY_SOME` | `/proc/pressure/memory` some avg10 >= 5 |
| `MEMORY_FULL` | `/proc/pressure/memory` full avg10 >= 2 |
| `IO_FULL` | `/proc/pressure/io` full avg10 >= 10 |
| `MEM_AVAILABLE` | `/proc/meminfo` MemAvailable < 8589934592 bytes (8 GiB) |
| `SWAP_FREE` | SwapFree < 10 percent of SwapTotal, when SwapTotal > 0 |
| `CGROUP_HEADROOM` | agents.slice memory.high minus memory.current < 4294967296 bytes (4 GiB), when memory.high is numeric |

Each session runs in its own systemd scope inside agents.slice, with a `MemoryMax` of 16 GiB and
a quarter of that as swap. When the programs in a session together need more, the kernel ends one of
them, usually the largest. The agent sees its command end with status 137 and goes on. Sometimes the
kernel ends the agent right after its command. The session then ends without an answer, as it also does
when the agent itself is the largest program. The limit includes files in memory-backed folders such
as `/dev/shm`. They stay after their program has ended, so filling them can end the session too.
There is deliberately no lower `MemoryHigh`, which would only slow a runaway program down. To change
the limit for one launch, set
`AGENT_SESSION_MEMORY_MAX` to a positive decimal integer without leading zeros, optionally followed by
uppercase K, M, G or T, at most 1 PiB, for example
`AGENT_SESSION_MEMORY_MAX=24G python3 <method>/run.py ...`. Any other value uses the default with a
diagnostic. Without `systemd-run`, the launcher creates no session scope and applies no
per-session memory limit; existing cgroup limits still apply. Before systemd 253 the launcher leaves
`OOMPolicy=continue` out, which those versions don't know for scopes and don't need.

The agents slice is found through `/proc/self/cgroup`'s user service, falling back to
`/sys/fs/cgroup/user.slice/user-<uid>.slice/user@<uid>.service/agents.slice/`.

For investigations needing web research, use `--role investigator --family claude --web`.
Claude adds `WebSearch` and `WebFetch` to its read-only `Read,Grep,Glob` tools and reads the live
project, including uncommitted files. The session's own tools cannot write files, run shell commands
or read the private folder, which is hidden behind read-only empty mounts. The launcher saves the
final report in `--out`. Codex is not supported for web research because its configuration can
undo the session's isolation.

The user's, project's and local settings, plugins and hooks are off. Claude web investigators use
`--safe-mode`, empty `--setting-sources`, `--settings '{"disableAllHooks": true, ...}'`, `--no-chrome`
and `--strict-mcp-config`: installed plugins, skills, user/project/plugin hooks, MCP servers and
settings-based command helpers do not load. This includes `apiKeyHelper`, `awsAuthRefresh`,
`awsCredentialExport`, `otelHeadersHelper`, status-line and file-suggestion commands.
Authentication must work without these helpers. These options were checked against Claude Code
2.1.321; CLIs without safe mode fail argument parsing, with no fallback to user settings.
The result header records `Web access: requested` and the applied tool, settings and hook restrictions.

The launcher refuses `--web` with exit 2 for the Codex family, for roles other than investigator,
or together with `--writable` or `--network`. It also refuses private paths in the brief,
a missing or failing private-folder shield, and any of these local managed-policy sources,
whatever they contain, before starting the agent:

| Platform | Checked Claude policy locations |
| --- | --- |
| Linux/WSL | `/etc/claude-code/managed-settings.json`, `managed-settings.d/`, `managed-mcp.json` |
| macOS | The same names under `/Library/Application Support/ClaudeCode/` |
| Windows | The same names under `C:\Program Files\ClaudeCode\` |
| macOS managed preferences | `/Library/Managed Preferences/com.anthropic.claudecode.plist` and `/Library/Managed Preferences/<username>/com.anthropic.claudecode.plist` |

Locations follow the [Claude managed settings documentation](https://code.claude.com/docs/en/managed-settings).
An existing drop-in directory is refused even when empty. Failure to establish or inspect a location
also refuses the launch. The result says `Result: launch refused` and gives the reason in its
header and stderr. These policy checks do not run without `--web`.

Not covered: policy delivered by the account's organisation from the server, and configuration the
launcher does not know of. Whoever controls those can change what a session does. This includes
server-policy caches, Windows registry policy, inherited Windows policy on WSL and other OS
preference stores beyond the listed files. Files can change after inspection. The filesystem
shield's other limits are described below; this is bounded local isolation.
Web claims in reports must cite their source address. Pages are untrusted input; the session can
send out what it can read, so do not use it in a project whose files must not leave the machine.

For fixture tests, each policy location can be replaced with an `AGENT_WEB_` environment variable:
`CLAUDE_MANAGED_SETTINGS`, `CLAUDE_MANAGED_DROPINS`, `CLAUDE_MANAGED_MCP`, and, on macOS,
`CLAUDE_MANAGED_PREFERENCES`, `CLAUDE_USER_MANAGED_PREFERENCES`.
These replace only the launcher's inspection paths; they do not configure Claude.
Use only fixture paths for these overrides when checking fixtures.

To reproduce a refusal without changing your own configuration, prepare a throwaway repository,
brief, private root and managed-settings fixture. This refuses before an agent starts:

```sh
probe=$(mktemp -d)
git init -q "$probe/repo"
mkdir -p "$probe/private"
printf 'Investigate the project.\n' > "$probe/brief.md"
printf '{}\n' > "$probe/policy.json"
AGENT_WEB_CLAUDE_MANAGED_SETTINGS="$probe/policy.json" \
  python3 scripts/run.py --role investigator --family claude --web \
  --repo "$probe/repo" --method "$PWD/product" --private "$probe/private" \
  --brief "$probe/brief.md" --out "$probe/result.md"
```

Use `AGENT_WEB_CLAUDE_MANAGED_MCP="$probe/policy.json"` instead for the managed MCP refusal.
For drop-ins, create an empty `$probe/policy.d` directory and use
`AGENT_WEB_CLAUDE_MANAGED_DROPINS="$probe/policy.d"`. On macOS, any existing fixture file, even
empty, supplied through a managed-preference override exercises that refusal.
Remove the throwaway folder after use.

Without `--web`, investigators retain their existing permissions: the live project and private
records are readable, with no private-folder shield. Claude gets only `Read,Grep,Glob`, without
web tools or shell; Codex uses its read-only sandbox and user configuration without plugins
and connected apps, including configured web search and MCP servers. Sign-ins stay hidden from them as well ([Sign-ins](#sign-ins)). This default is not an offline guarantee.

For Codex builders and verifiers, add `--network` when checks need local servers, child processes
from Node or network access. Without it, the user's network configuration applies. Add
`--writable DIR` for a directory outside the usual writable roots, for example
`--writable ~/.gradle` for a build cache. These permissions are independent: `--network` does not
open extra directories. There is no full-access option because these cover the known needs.
Builds started through `gradle` or `gradlew` get a per-session daemon registry via `GRADLE_OPTS`, overriding any caller registry setting, so each session's first build starts a daemon and sessions never share one. A script that replaces `GRADLE_OPTS`, or a build started another way, shares daemons again. A cache path with shell-special characters skips this, with a warning.

Challengers and reviewers run on a snapshot of committed, staged and uncommitted files, including
untracked files up to 5 MB. Ignored files and larger untracked files are omitted; oversized files appear in
the answer's header. Check that list before trusting a review. The answer and its header are saved
at `--out`, with agent stderr, preflight output and MCP discovery stderr in a sibling `.log`.
Nonempty verifier evidence is copied into a staging directory with a fixed-length name on the
result filesystem and moved into the sibling `<output-stem>-evidence` folder once the copy is
complete. Regular files and directories are copied, and symbolic links are reproduced as links.
A regular file with more than one hard link is never copied, because its other name may lie outside
the session. One such file, also a link made on purpose, counts as a failed evidence copy: nothing
is copied and the session folder is kept (see below). Agents should copy files into the evidence
folder instead of hard-linking them.
Named pipes, sockets and other special entries are skipped without opening them. When entries
are omitted, the `Evidence:` header gives the count. Empty evidence creates no sibling folder.
Empty answers fail.
Temporary session folders and their worktrees are normally removed after the run. Removal makes
read-only folders inside the session writable but never changes a file's permissions, since an agent
may have hard-linked a file from elsewhere.
Verifier pool slots remain for reuse.
Use one suffix per result stem: `r.md` and `r.txt` share a lock, log and evidence.
While a launcher runs, `--out` and its siblings (`.log`, `-evidence`, `.lock`, `.attempt-N`) belong to it.
Earlier results, logs and evidence are kept as `.attempt-N` siblings, retaining the output suffix
(for example, `answer.attempt-1.txt` for `--out answer.txt`). The result file decides; exit 2 means
refused (and then the file says so) or the destination cannot be claimed (an earlier result may
already have moved to `.attempt-N`; stderr says why). Exit 1 with
`Result: failed: cannot save answer: <error>; answer left in <session folder>` means the agent ran
but saving its answer failed, for example because the answer file has more than one hard link or the
results folder became a link during the session. The `Session folder:` line locates the answer and any verifier
evidence, which stay in place. Evidence copying is skipped. Remove the folder manually after
recovering the files. If the result cannot be written, the same failure and folder are reported
on stderr (best effort). Exit 3 means a saved answer with exit 0 and failed cleanup. The header's
`Exit code:` keeps the agent's code, including when cleanup fails.
Exit 4 means the verifier's candidate source changed or could not be confirmed; its saved answer has
`Result: source check failed`. This overrides the agent's exit status while `Exit code:` keeps
the agent's code. An answer-save failure still reports `Result: failed: cannot save answer` and
keeps the source finding and exit 4. A handled signal retains its usual exit status.
`Cleanup: pending` means the answer is saved and cleanup is still running; its final status is
`Cleanup: ok` or `Cleanup: failed: <what>; …`. If evidence copying fails, or if stopping the
agent fails and the copy is skipped, the original evidence stays in the retained session folder.
The launcher reports its location on stderr and, when writable, on a single `Evidence:` line
in the result header: the evidence folder, or the session folder when the evidence entry is not a
folder. Retention also applies if the final header update fails. When the launcher
retains a session folder, it leaves the worktrees in that folder registered and in place. A later
launch can prune a retained session folder under the usual 14-day idle rules. A copy failure leaves
the saved answer, `Result:` and recorded exit code intact. A non-zero agent code or source-check
failure survives cleanup failures.
A handled signal is recorded as `Signal: <number>` and exits with 128 plus that number, including
after the answer was saved. The header's `Exit code:` retains the original outcome.
The result file decides what completed: a late signal never replaces a saved answer. Once the final
status is written, further signals are ignored and the exit status matches the recorded outcome.
`Result: running` means the launcher is running or was killed. Check with `run.py --wait <out>`,
which reads the lock table without taking the lock (a probe with `flock` would make a launch to the
same output refuse while it holds the lock). An output ending in `.log` or `.lock`,
an existing directory, a stem ending in `-evidence`, or a name containing `.saving-` or `.attempt-`
is refused before claiming or archiving anything.
Web sessions add `Web access: requested` and record their read-only tool
restriction and safe mode, excluded settings, disabled hooks and strict MCP configuration in
`Requested sandbox:` and `Requested environment:`.
The header records the executable's absolute path, `Shield:`, and, for Codex, `Requested sandbox:`, `Network:`
and `Requested environment:`. The requested environment is `restricted` (with any MCP refusal
reason) or `user configuration without plugins and apps`. If snapshot or worktree creation fails before discovery, it is
`restricted; discovery did not run`.

The header's `Write bytes:` line reports, in MiB, the bytes sent toward disk-backed storage from
just before the session folder is created until the agent has been stopped and waited for, by the
launcher and the children it waited for (and theirs, in turn). It includes data deleted before it
reached the disk, and is `unavailable` when `/proc/self/io` cannot be read or parsed. Writes inside a
tmpfs folder add nothing; writes elsewhere, such as Git objects in the repository, still count. It
misses descendants that no parent waited for, and saving the answer and cleanup. Which systemd
scope a process ends up in does not decide this: a daemon's writes count only if it is reaped
through the launcher's waited process tree (verifiers adopt and reap their orphaned descendants).
Shared-daemon writes can therefore be charged to the session that started the daemon.

Verifiers test the commit that HEAD names when the launcher starts. Commit before verifying:
staged or unstaged tracked changes, including conflicts, refuse the session before a checkout is
leased. Untracked files of any size stay in the source tree and are omitted from the verifier's
checkout; the header names at most 20, then reports the remaining count. A forgotten file must fail
verification. `Snapshot commit:` records the committed candidate, even if the builder commits again.

After the agent and its supervised descendants stop and are reaped, and before checkout removal,
reset or lease release, `Source check:` reports the candidate and baseline separately as `unchanged`,
`changed` (with checkout and paths, never file contents), or `unconfirmed` (with the reason).
With `--before none`, the baseline is `not applicable`. Checks compare against the pinned
`Snapshot commit:` and `Before checkout:` commits, including index changes, HEAD, raw checkout
bytes and modes, and checkout identities. Before-checkout changes or an unconfirmed before check
are reported only: that checkout is the verifier's writable workspace. Untracked non-ignored
files are listed but do not fail the result; ignore rules added during the session can hide
them from the report. Ignored build output and the evidence folder are allowed.
Findings survive slot reuse and result archiving. The check
detects lasting changes, not an edit–test–restore: an unchanged result does not prove that every
test ran on unchanged source. An incomplete candidate check fails too; a failed process stop keeps the
session and evidence locations in the header.

The first verifier launch into a results folder (the `--out` directory) needs `second-look.md` there: a
regular file (hard links pass), not a symlink, non-empty, in which whoever built the work says what a last search for faults
tried, found and repaired ([Second look](../product/guides/second-look.md)). Otherwise the launcher writes
`Result: launch refused` with a reason and exits 2, before it leases any checkout. It judges only that the note
is there. Folders that already hold a counted result don't need it. `--out` cannot name it, and inside the
repository it stays out of review snapshots like the launcher's own files.

The first two verifier launches into one results folder need no round decision. Before a third or later launch leases any checkout, `round-decision.md` in that folder must
be a regular file, not a symlink, non-empty after stripping whitespace, and modified after the newest
counted result. Otherwise the launcher writes `Result: launch refused` with a reason and exits 2.
Keep the same results directory for a piece of work across repaired candidates, restarts and routes. Reconcile earlier
attempts before switching. Record the security or data-loss defect still open under the [recovery rules](../product/guides/recovery.md),
a redesign or narrower scope with reasons, or grounds for an environment, contention or flaky retry.
The launcher checks freshness and nonempty content. The owner judges progress and limits. An accepted decision adds `Round: <n>; decision: round-decision.md` to the
header. Every later launch needs a decision newer than the newest counted result.
Concurrent launches in that folder serialize counting and writing their running markers, even
when they use different output stems.

Each regular result file whose header says `Role: verifier` counts once, whatever its stem or
suffix, including `.attempt-N` archives and interrupted or failed runs. A `Result: running` marker
counts even if its launcher was killed: the agent may have run. `Result: launch refused`, other
roles and results in other directories do not count; other roles are never gated. The decision, `second-look.md`,
`.saving-*` temporaries, `.log` and `.lock` files (including archived siblings), entries ending in
`-evidence` (files or directories, including archived siblings), subdirectories and their contents
never count. The scan reads at most 64 KiB of each file's header; headers that do not end within
that bound are skipped and named on stderr. Launcher header values are capped at 4 KiB so
classification fits within that bound. Symlinks, hard links, special
files and unreadable files are skipped and named on stderr. `--out` cannot name `round-decision.md`:
that destination is refused on stderr before anything is written or archived.
See [Recovery](../product/guides/recovery.md) for repair briefs and decisions.

If the candidate contains `.agents/preflight`, the launcher runs it in the candidate checkout
after admission and checkout leasing, before starting the verifier, with the session's temporary folder.
The round gate refuses before admission or any lease. Use this executable regular file
for the project's cheap checks. A symlink, directory or nonexecutable file refuses the launch.
Exit 0 records `Preflight: passed in <s> s`; the verifier receives the same checkout and build
output. A nonzero exit, timeout or changed tracked files refuses the launch with exit 2, without
starting an agent. Combined stdout/stderr stays in the sibling `.log`; refusals include its last
50 lines. The default timeout is 900 seconds (`AGENT_PREFLIGHT_TIMEOUT`), separate from `--timeout`.
Preflight descendants are stopped before verification or lease release, including after launcher
signals or death. The before checkout and other roles never run it. Without a committed preflight,
launching is unchanged and the verifier header says `Preflight: none`.

Verifier checkouts are leased without waiting from `<cache>/am-pool/<name>-<repository hash>/`,
where `<cache>` follows `XDG_CACHE_HOME` below. The name comes from the main repository and the hash
from its resolved Git common directory. Main trees, linked worktrees, symlinks and subdirectory
`--repo` paths share one pool; different repositories with the same name do not. No Agent System
entry is required. Every verifier uses a Linux lease guard (`prctl` and
`/proc/<pid>/task/<pid>/children` for descendant cleanup). Each repository has
**5 slots**, using up to five built trees of disk space. Existing slots 1–3 and their metadata
and locks remain reusable after an upgrade; slots 4–5 are created only when needed.
Repositories using `extensions.refStorage=reftable` bypass the pool and create one fresh session
worktree per requested checkout, removed at session end; they do not retain warm build output.
Before each use, a slot is reset to the detached candidate and cleaned of tracked edits and
untracked files, including nested repositories. Slot resets and content checks run with Git hooks
disabled, including relative `core.hooksPath` hooks. Ignored build output remains warm. Source working
files, index, branches and config stay untouched.
Every reset removes FIFO/socket files and ignored symlinks whose resolved target is outside the
slot, together with the top-level ignored folder containing such a link (a top-level link is
removed itself). Targets are never removed. Internal dependency links, including dangling ones,
stay warm. Python virtual environments whose interpreter symlink points outside the slot are
removed by this rule (including `.venv`) and must be rebuilt on every lease.
Files ignored only through the user's global `core.excludesFile` are removed every time;
projects should ignore build folders in their own `.gitignore` to keep them warm. A default ACL
on a tracked directory is not reset; this is a known limit of checkout reuse.

Verifiers require `--before <commit>` to lease a second writable slot at a baseline commit, or
`--before none` to start without a before checkout. Its path and resolved commit (or explicit
absence) are in the prompt and the `Before checkout:` header. If a before state is needed after
all with `--before none`, make an ad-hoc shared clone inside $TMPDIR and reuse it between cases.
Build each source tree only into its own build folder. Never point one tree's build output
(`CARGO_TARGET_DIR`, Gradle build directories, `node_modules` links) at another tree. Candidate and before leases
use the same pool. Slots are ranked without locking: those needing no deep clean first, then
new slots before existing slots needing a deep clean. Within each group, the fewest changed
paths from the last commit to the requested commit wins, then the lowest slot number. When
candidate slots rank equally, leave the best baseline slot for the before lease if possible. Slots
without usable metadata come last. Each lease tries that order without waiting,
skipping busy or unusable slots, and recomputes cleaning after taking its lock.
When all slots are busy, the launcher creates a full temporary checkout in a
session worktree and says `pool busy or slots unusable` in the header. Session cleanup never removes
a pool checkout.

Slots are deep-cleaned, including ignored files, after 20 uses since the last deep clean (failed
runs count), when a lockfile or toolchain/build definition changes in either direction, and with
verifier-only `--clean-checkout`. The fixed list covers npm/yarn/pnpm, Cargo, Gradle wrapper
properties, Go, Python requirements/uv/poetry and pyproject.toml/setup.py/setup.cfg,
Gemfile.lock, composer.lock,
flake.lock, bun.lock/bun.lockb and toolchain pins (except .java-version). Gradle build/settings
files, gradle.properties, version catalogs, *.lockfile files and .java-version do not trigger
pool cleaning. Gradle can retain stale output when a removed task no longer produces generated
sources still referenced by a `srcDir`, or copy/package output that another task reads. When a
candidate removes Gradle tasks or generated source folders, verify with `--clean-checkout`.
Changes to any Cargo.toml also trigger a deep clean, as do deleted or renamed-away main.rs files
and files under any src/bin/ directory: Cargo can otherwise leave an obsolete executable in target/. A source file
left untracked that was tracked in any commit held by the slot since its last deep clean also
forces a deep clean, so stale output from another lane cannot hide that forgotten file. Counts
and commit history survive restarts; metadata without that history forces a deep clean on upgrade.
If any recorded commit is missing from the repository, the slot is deep-cleaned because its
forgotten-file history can no longer be checked completely.
Missing/corrupt metadata or interrupted resets force cleaning; broken checkouts
are recreated, with a fresh session worktree as a fallback. The header says whether a reset was
warm or deep and why; `new slot` means the checkout, metadata and temporary metadata were all absent.
Pool reset writes count in `Write bytes:`.

Gradle and Cargo incremental builds must notice deleted source files; the tests exercise this with
a still-referenced deleted Java class and Rust module, plus a removed Cargo executable. Gradle
must also reject a removed dependency still used by Java code and a removed settings project
still referenced by another project, on both warm output and a fresh checkout. The Cargo
manifest and executable-source deep-clean rules prevent obsolete binaries from passing a check.
Custom output paths, other build systems and custom build scripts may still reuse stale ignored
output incorrectly. Changes to package.json alone do not trigger a deep clean; `npm ci` reinstalls
node_modules anyway. Retry with `--clean-checkout` after an environment-looking failure and report
both results; a warm pass alone cannot establish that a custom build is correct. No shared Rust
compile cache (sccache) is configured.

A Linux subreaper supervisor holds the pool locks outside systemd-run, stops and waits for the
agent's descendants, and releases locks only after they are gone. If the launcher is killed, the
supervisor stops the agent and its descendants, keeps its leases until they are reaped, and removes
the orphaned session folder. A launcher killed before its lease guard starts can leave its session
folder under `<cache>/am`; Git children handling reset, removal or validation of a leased slot inherit
its locks until they exit.
Sessions without a lease guard (builders, investigators, challengers, and reviewers) killed outright can also leave their folder and worktree
registrations. After confirming their processes have stopped, delete the specific session folder,
then run `git -C /path/to/project worktree prune` in its repository. Check for unrelated stale
registrations before pruning.
This does not rely on systemd-run forwarding file descriptors. Pool supervision requires Linux.

Codex challengers and reviewers read the snapshot through `git show <snapshot>:<path>`,
`git grep <pattern> <snapshot>` and `git diff`. Only root `AGENTS.md` and `CLAUDE.md`, if present,
are materialized; the index is clean. `--full-checkout` does
not change this Codex behavior. Builders and investigators keep their existing checkout behavior.

For **Claude** challengers and reviewers, keep an optional
`<private>/projects/<id>/review-leave-out.txt` beside the project's private records. The launcher
gets the ID from the first line of `AGENTS.md` in `--repo` and uses its default private root or
`--private`. A subdirectory `--repo` without its own `AGENTS.md` gets a full checkout. Setup never
creates or changes this list. Put one literal repository-relative file or directory path per line;
trailing slashes are allowed. Spaces are part of the path and lines are not trimmed. Lines starting
with `#` are comments. Absolute paths, the repository root and paths containing a `..` component
warn and are ignored. Entries targeting the repository root's `AGENTS.md`, `CLAUDE.md`, `.claude`
or `.codex`, including their contents, also warn and are ignored. Paths matching nothing are
ignored. A missing or empty list gives a full checkout; an unreadable or invalid UTF-8 list warns
and gives a full checkout.

Listed paths remain in Git but are absent from the checkout. The prompt and answer header name
them; agents should say if their checks need those paths. If the snapshot changes a listed path,
the launcher uses a full checkout and explains why. A review of committed changes already on HEAD
is not detected by this fallback: pass `--full-checkout` when the reviewed range touches listed
paths. Also use `--full-checkout` whenever a Claude check needs all files; it skips reading the list.
If Git checks out the listed paths anyway, the launcher reports a full checkout.

Every checkout skips the Git post-checkout hook, and the launcher's own Git commands run no other
hook of the repository either: a hook can lie in the work tree, where an agent may write, and would
run outside its sandbox. Filters such as Git LFS still run.

Every role except an investigator without `--web` shields the private folder, including shell access: Codex uses a
permission profile denying its paths; Claude uses bubblewrap to hide it behind read-only empty
mounts and keeps its Read/Edit deny settings. The header says `Shield: private folder denied (codex
permission profile)`, `Shield: private folder hidden (bwrap)` or `Shield: none (investigator)`.
Missing bubblewrap, a failed namespace probe, or `sandbox_mode` in the Codex user config
(`$CODEX_HOME/config.toml`, otherwise `~/.codex/config.toml`) refuses a shielded launch with exit 2
and `Result: launch refused`. Preflight runs inside the bubblewrap shield; the system bus is not covered. The shield also cuts off the user's
session services through the runtime directory and X11 sockets. Services reached by abstract socket
or localhost network port, pre-existing hard links and bind mounts are not covered by the filesystem
shield. Claude web investigators additionally disable configured integrations as described above.
Codex builders, verifiers and investigators keep the user's MCP servers, but no plugins or
connected apps.
Give checking sessions only the brief, role contract and evidence they need.

## Sign-ins

No launched session, investigators and the verifier's preflight included, can read `~/.ssh`,
`~/.aws` or `~/.config/gh`. The launcher hides those that exist by their resolved path, so a link
to them leads nowhere either: Codex gets a `deny` in its permission profile, Claude and the preflight
an empty read-only mount, Claude also Read/Edit deny settings. It drops `GH_TOKEN`, `GITHUB_TOKEN`,
their `_ENTERPRISE_` forms and every `AWS_` variable from the session's environment.
The header names what is hidden: `Sign-ins hidden: <paths>`. The sign-ins of Claude and Codex
themselves stay usable, and so does everything beside the hidden folders.

So `gh`, and Git over SSH or with `gh` as its credential helper, are signed out in a session. Do such
steps in the session that launches.

A launch is refused with exit 2 when a folder can't be hidden: it leads to a folder that holds the home
folder, the repository, the method, the private folder, the cache or a writable root; its path has
characters the permission rules can't carry; bubblewrap is missing or fails for a Claude session; or
Codex's `sandbox_mode` is set. Without any of the three folders, investigators start as before.

Not covered: folders created after the start, copies, hard links and bind mounts elsewhere, a key elsewhere
that `~/.ssh` only links to, `gh` or AWS settings moved by a variable, keyrings, Git's own credential files
(`~/.git-credentials`, `~/.config/git/credentials`), Git remotes with a password in them, dotenv files, and
MCP servers that Codex starts outside its sandbox. `SSH_AUTH_SOCK` is handled as before: unset inside the
Claude shield, kept elsewhere, though a shielded Codex session can't open the runtime folder.

## Project worker notes

Put facts about what a worker's sandbox cannot do and the working alternative in
`<private>/projects/<id>/worker-notes.md`. The launcher reads the project ID from the first line
of `AGENTS.md` in the folder given as `--repo` (for a verifier, the root of that checkout). It
reads notes anew for each builder and verifier launch and appends matching sections after the
brief, under a fixed heading identifying the orchestrator as their supplier.
Other roles do not read this file.

Use `## all`, `## builder`, `## verifier`, `## codex`, `## claude`, or combinations such as
`## builder codex`. Headings are case insensitive; every role or family word must match the
session, while `all` matches everyone. The family comes from `--family`, independently of model
names. Keep the whole file within 400 whitespace-separated words, including headings, with no
non-blank text before the first section. Do not name the private folder's path in the notes.
A malformed file refuses builder and verifier launches with exit 2 and `Result: launch refused`;
notes must be readable UTF-8 regular files with a single hard link; a symlinked notes file refuses.
If the project cannot be located or its folder path cannot be opened without following symlinks,
the launch proceeds without notes.
Missing or empty notes, or no matching sections, leave the prompt unchanged. The single-line
`Worker notes:` result field records the file, selected headings and attached word count, or
that none applied. Running setup again preserves existing notes.

## Hidden folders

A project can keep folders away from the sessions that build and review. Put their paths in
`<private>/projects/<id>/hidden-folders.txt`, one per line, absolute or starting with `~/`; blank
lines and lines starting with `#` are skipped, and white space at the ends of a line is not part of
the path. The launcher finds the file as it finds the worker notes, reads it at every builder,
challenger and reviewer launch, and hides each folder with the private folder's shield: for Codex a
deny entry in the permission profile, for Claude a read-only empty mount and Read/Edit deny
settings. Verifiers, which run a project's held-out checks, and investigators do not read the list.
The header names what was hidden in `Hidden folders:`, each folder once by its resolved path, of
nested folders the outermost. Setup never creates or changes the list.

A list that cannot be honoured refuses the launch with exit 2 and `Result: launch refused`, so that
no session starts unprotected: a file that is not a readable UTF-8 regular file with a single hard
link, or an entry that is relative, missing or not a folder, that holds a control character or
one of `* ? [ ] { } ( ) \`, that overlaps the repository, the private folder or the launcher's
session and checkout-pool folders, or that holds the home folder or the method folder. An entry that
is a symlink hides the folder it points to. A `--writable` root that overlaps a hidden folder is
refused.

What this does not cover: the shield's limits above (pre-existing hard links, bind mounts, services)
apply; copies of the data elsewhere stay readable, and so does a listed folder that another process
moves or replaces while a launch is under way: folders are checked and hidden by path. Sessions the
launcher did not start are not covered: an orchestrator, and the subagents it starts itself, read
everything. Folders inside the repository cannot be listed, and whatever is tracked in the
repository or its history stays readable through Git. A session already running keeps the list it
started with. The list is found through the first line of the repository's `AGENTS.md`; where the
project cannot be located, the launch proceeds without hiding and without a `Hidden folders:` line,
so a session that changes that line switches the hiding off for later launches.

## Mixed versions

A version warning does not stop a launch. Before launch or resume reconcile earlier
attempts and compare the project entry, installed guides, contracts and brief. Apply
exceptions only when all agree. An older entry requiring a stop after a second failed
verification still governs until upgraded. Never treat a successful launch as permission.

## Combining checks

Use separate reviewer and verifier invocations here. A verifier skips reviewer folder
hiding, keeps the user's Codex MCP servers, may write and can run candidate preflight before
review. A second contract in its prompt cannot enforce the reviewer boundary.

This launcher takes one brief per invocation. Use separate challenger sessions here.
On eligible interactive hosts save both answers under one challenger header with
`Role: challenger` and `Start UTC:` on separate lines followed by a blank line.
Freeze the first answer before revealing the draft. Add `End UTC:` to that header on
completion. Count actual sessions only.

## Manual verification

Follow the [handover guide](../product/guides/handover.md) and
[recovery rules](../product/guides/recovery.md) even when switching between manual and launcher
sessions. Use the same private results directory for the piece of work. Reconcile legacy
attempts before switching. Hold if either route would miss any attempt.

A first manual verification needs `second-look.md` in that directory too; there nothing enforces it.
Before each manual verification, acquire an exclusive `flock` on the results directory
itself. While holding it, count attempts under the rules above, check the limits and require
a fresh `round-decision.md` before every third or later attempt. Before starting work,
atomically publish a durable, unique regular file such as `manual-2.md` in that directory.
Use a fresh name, never overwrite an earlier result. Start with these lines, substituting
the actual UTC timestamp, and include a blank line after the header.

```text
Role: verifier
Start UTC: 2026-12-14T12:00:00+00:00

```

Release the directory lock only once the record is durable and visible. Keep it even if
interrupted before the first answer. Append the unedited answer below the header so the
attempt counts exactly once. Track manual sessions through the host.

Use a fresh isolated verifier session on the detached exact commit. Prepare it without
executing repository code or hooks under the operator's privileges. Use the role model
from `models.md`, the installed contract, brief and verification guide.

Run `.agents/preflight` if present at the start of the verification phase,
inside the verifier sandbox. Require an executable regular file, exit 0 and tracked files
still matching the candidate. Keep build output for verification. Retain evidence outside
the repository and remove the temporary checkout after checking. Builders run project
preflight before handing back except for isolated disposable trials shown for user judgment.

Manually started third and later verifications need the same fresh `round-decision.md` in the
task's results folder before starting.
Commit the candidate before verification. Uncommitted work may go through `run.py` for a
challenger or reviewer snapshot.

## Counting sessions

`python3 scripts/count.py <tasks folder>` (in this repository, not installed) reads the result
files under a project's task folders. It counts sessions, hours, results and verifier
verdicts by role from launcher headers. A task can also appear through Git activity
or a recorded cost. The last `- Cost:` line supplies the cost. With `--json` a missing
cost is `null`. Work without a launcher header adds no session to these totals.
Folders whose name ends in `evidence` are skipped; of a file larger than
32 MB only the first megabyte is read, so its verdict may be missed.

It also estimates how much of each task's time was waiting: `time: elapsed … h; active … h (folder
changes …, sessions …); waiting about …%`, and for a task whose record's first `- State:` line says
active, awaiting or paused, the time since its last activity. Something worked during a launcher
session (its header's start to end; one without an end time counts as a moment) and in the hour
before each commit that changed the task's folder, read from the Git history of the repository
holding the tasks folder; this needs the private folder to be committed regularly, about every hour.
Elapsed runs from the first activity to the last, or to now for an open task. The figure is an
estimate: a whole hour counts for any change in it, and work that touched neither the folder nor a
launcher session is not seen. On nine tasks whose waiting had been reconstructed by hand from
transcripts it gave the same elapsed time within about an hour and the same order of tasks, and read
0 to 25 percentage points lower. The history is read with the Git on the path under the user's and
the repository's Git configuration, which is trusted as for any Git command; a Git too old for
`--no-lazy-fetch` gives no history. It does not judge whether a wait was wanted. `--now <time>`
counts as of an earlier moment.

## Environment

| Variable | Effect |
| --- | --- |
| `AGENT_CLAUDE_MODEL` | Claude launcher model and the builder definitions generated at setup; default `claude-opus-5-6` |
| `AGENT_CODEX_MODEL` | Codex launcher model; default `gpt-6.2-sol` |
| `AGENT_CODEX_EFFORT` | Codex reasoning effort; default `high`. Values pass through to the CLI, which rejects unsupported values. |
| `AGENT_CLAUDE_CMD` | Claude executable name or path; default `claude` |
| `AGENT_CODEX_CMD` | Codex executable name or path; default `codex` |
| `AGENT_PREFLIGHT_TIMEOUT` | Verifier preflight timeout in seconds; positive finite number, default `900`. Does not count against `--timeout`. |
| `XDG_CACHE_HOME` | Session and pool cache root; defaults to `~/.cache` when unset, empty or relative. Sessions use `am/<8 random characters>/` beneath it. |

Set the model variable when running setup to change generated Claude builder definitions; rerun
setup for each project to update its copy. Command variables take a single executable, without
extra arguments.

Each session sets `TMPDIR`, `TMP` and `TEMP` to its disk-backed `tmp/` folder and removes the
session folder after the run. With a home folder such as `/home/alice`, the default TMPDIR is 34 bytes. If its
resolved path exceeds 62 bytes, the launcher warns on stderr and starts anyway. This budget is
for Chromium's typical socket name on Linux; the warning does not make sockets work. Use a
shorter absolute `XDG_CACHE_HOME` if needed. After upgrading, `<cache>/agent-method/sessions/`
can be deleted once no session started by an older version is running.

On Linux, when Mesa's glvnd file `/usr/share/glvnd/egl_vendor.d/50_mesa.json` exists, the Codex
session's launch command gets `__EGL_VENDOR_LIBRARY_FILENAMES` set to that file and
`__GLX_VENDOR_LIBRARY_NAME=mesa`, replacing any values from the caller. The launcher's own scope and
lease wrappers around that command also see them; they load no graphics libraries. Codex's sandbox
shows no GPU device, so another vendor can fail there. On an NVIDIA host, for example, Xvfb crashed at
start-up and GL clients could not create contexts. Mesa renders in software when no GPU is available,
so private displays and GL clients work. Commands that Codex rules run outside its sandbox get these
values as far as Codex's shell environment policy passes them on; a command there that needs a GPU
vendor sets its own. The verifier preflight, MCP discovery and Claude sessions keep the caller's values.
When the sandbox's network isolation refuses the X server's socket, builders and verifiers need
`--network` for a private display.
