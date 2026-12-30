# Setup, upgrading and removal

Details behind the [README](../README.md)'s install section.

## Install

You need Git, Python 3.13 or newer, and Claude Code and/or Codex installed. Check Python first:

```sh
python3 --version
git --version
```

Clone this repository; setup needs a Git clone, not a ZIP download. The target project must also
be a Git repository (run `git init` there first if needed).

```sh
git clone https://github.com/eliasjustus/agent-system.git
cd agent-system
python3 scripts/setup.py --project /path/to/project --id my-project
```

Replace `/path/to/project` with your project's path. Choose a unique lowercase project ID for
each project: a reused ID shares private records, and IDs differing only in case can collide on
macOS.

Setup copies the method to `~/.local/share/agent-method`, writes the project's `AGENTS.md` and
installs `.claude/agents/builder.md` when that path is absent or contains a generated builder.
It recognises a generated builder by the front matter it writes: the `name: builder` line, its
description line, one `model:` line and the closing `---`. Setup overwrites edits below that
front matter and excludes the generated file from Git unless already tracked; a file whose front
matter was changed or left open counts as project-owned. The same recognition applies when
`.claude` or `.claude/agents` is a symbolic link. Setup keeps project-owned definitions, including a
`builder.md` that is a symbolic link or has multiple hard links, and adds no Git exclude line
for them. Remove the project-owned definition yourself to get the generated one on the next install.
Setup refuses a `--method` folder that holds the project's `.claude/agents` folder or lies inside
it. It also refuses overlap with the source or private root and a method folder
containing the project root. A `.claude/agents` that
is a symbolic link is compared at the folder it points to, so a method folder at the project's
`.claude` is not refused then: keep the method folder outside the project's `.claude`.

Setup creates private project records and user preferences under the default `~/dev/agent-private`,
preserving existing private files. Use `--dry-run` to preview changes. A foreign or hand-edited
`AGENTS.md` requires `--force` to replace. Inspect the diff before doing so. An `AGENTS.md` that is a
link or has more than one hard link is refused, also with `--force`, because writing it would change
the file behind it. Setup ignores inherited Git
variables that select a repository, such as `GIT_DIR`. Both preview and
install apply the same checks to the method path and builder definition, regardless of `--force`.

You can choose paths with `--private /path/to/private` and `--method /path/to/method`. Use one
private root per method install: reinstalling with another `--private` changes the installed
launcher's default for every project using that install. An explicit launcher `--private` overrides
that default.

Keep the method and private records in separate, non-overlapping directories. Setup compares
resolved root paths and existing directory identities. It also checks the user and
project record directories and their immediate links, including links for tasks,
findings and topic pages. These paths must also stay outside the method along the
way to their targets. A link inside the method can disappear on upgrade even if its
target survives elsewhere.

Existing directory names follow filesystem lookup. When both paths have missing
components under the same directory, setup conservatively refuses possible overlaps
after case folding and Unicode canonical normalization. For distinct names on a
case-sensitive filesystem, creating one of the separate empty roots first lets setup
check the distinction. Keep the entire private tree independent of the method
folder. Setup does not scan arbitrary nested links inside task histories, follow every
mount alias or protect against concurrent changes. Keep paths stable through installation.
Older versions could replace records inside a custom method folder during an upgrade or rerun. If setup refuses overlapping roots, preserve the old
folder and records, choose a separate empty method directory and preview every project
before reinstalling. Check the records and links before resuming. Keep the roots separate
when rolling back to an older installer too.

## First session

1. Fill the generated `goals.md`, `knowledge.md` and `checks.md` in the private root's
   `projects/my-project/` folder, and `user/preferences.md`. Include how to run your project and
   its checks, and the commit policy in `knowledge.md` if local commits without pushing are not
   what you want.
2. Log in to Claude Code and/or Codex, then start `claude` or `codex` in the target project.
3. Check that the entry loads, for example with `/context` in a new Claude Code session. If it does not
   appear (older Claude Code versions do not load `AGENTS.md` themselves), create a `CLAUDE.md` in the
   project containing the line `@AGENTS.md`.

If the project or any parent folder has a `CLAUDE.md`, `CLAUDE.local.md` or `.claude/CLAUDE.md`,
Claude Code may read those instead of `AGENTS.md`. Put a line `@AGENTS.md` in the project's own
`CLAUDE.md`, creating it if only a parent has one. An import in a parent points at the parent's
file. Setup warns only about the project's own `CLAUDE.md`; check the loaded context yourself.

## Upgrade, rollback and removal

To upgrade, run `git pull` in this clone. For each project, preview and then apply setup with the
same ID and paths used originally:

```sh
python3 scripts/setup.py --project /path/to/project --id my-project --dry-run
python3 scripts/setup.py --project /path/to/project --id my-project
```

Include your custom `--private` and `--method` on both commands if you used them. Setup accepts
an absent path, an empty directory, or an earlier install. An earlier install has a regular `SOURCE` file with three lines giving the commit ID,
the dirty flag (`yes` or `no`), and the source checkout path, and regular `AGENTS.md` and `run.py`
files that begin as the entry and the launcher of every version began. A folder that carries all
of these is treated as setup's own, whatever else it holds. `SOURCE` may have multiple hard
links. Setup checks the resolved method path, so a symbolic link to an earlier install stays in
place while the target is upgraded. Setup refuses a foreign nonempty directory or a file before
making any changes. An identical rerun keeps the existing install. An upgrade replaces the whole
method folder, including files added to it. Private records are kept. Upgrading creates pool slots
lazily, and existing session caches need no migration.
To inspect a pool, read its `slot-*.json` files for slots 1–5 (commit, use count and commit history), run
`git -C /path/to/project worktree list`, and inspect its size with
`du -sh <cache>/am-pool/<name>-<hash>`. To remove a repository's pool safely, first stop its launcher
sessions and wait for their agents and supervisors to finish, including orphaned sessions. Then
remove each registered slot while holding its lock, checking it is free:
`flock -n <pool>/slot-N.lock git -C /path/to/project worktree remove --force --force <pool>/slot-N`
for each existing slot, with N from 1 to 5.
If the lock is busy, wait for its session to finish. Before deleting that repository's pool folder,
ensure no launcher can start. For a deleted slot folder, the same remove command usually clears its
registration; if it fails, remove only the matching entry under the common Git directory's
`worktrees/` whose `gitdir` names that slot. Do not prune unrelated worktrees. Never delete or
replace `.lock` files while launchers may start. Check that the pool registrations are gone before deleting
its lock and metadata files.

Every launch, of any role, first removes launcher storage that has gone unused, in every
repository's pool under its cache root, including pools of moved or deleted repositories:

- a pool slot whose last lease is more than **7 days** old (the modification time of its
  `slot-N.json`, which every lease rewrites) and whose lock no session holds: its checkout and
  metadata go, its lock file stays; the next lease of that slot builds it cold;
- a session folder under `<cache>/am` whose last activity (the newest modification time of
  anything in it) is more than **14 days** old, whose launcher no longer holds its lock, whose
  `agent-*-<folder>.scope` is not loaded, and in which none of the user's processes works or has
  its temporary folder. This includes a session folder kept after a failed answer save, evidence
  copy or agent stop. Copy what you need from it within 14 days.

A session folder counts as the launcher's when its name is eight letters, digits or `_`, its
mode is 0700, it holds a `tmp` folder, and it holds either the `.am-session` file launchers write
since this rule or an `answer` file. Folders older launchers left without an `answer` file (an
agent killed before answering) look like folders made by hand and stay; remove them yourself.
Pool slots count as the launcher's when they are `slot-N` with valid metadata in
`<cache>/am-pool/<name>-<hash>` and hold a worktree `.git` file. A session folder being removed is first
renamed to `.removing-<name>`, and a later launch finishes an interrupted removal; an empty slot
folder, or a checkout whose metadata an interrupted reset removed (aged by the folder's own
modification time), is removed too. A folder without read permission is kept and reported. Folders agents make by hand, symlinks and other files
stay, and nothing is removed through a path renamed or replaced during the removal. A folder
cleanup cannot read completely is kept and reported. A cleanup error is printed and never changes
the launch's result; the first launch after folders expire takes as long as removing them. These
protections are against what agents leave inside their own checkout and session folder (links,
pipes, read-only output) and against other launchers. Sessions that can write elsewhere in the
cache (Claude sessions, whose shield hides only the private folder, and the user's own sessions)
are trusted not to replace, mount or plant folders there. Each launch reads the metadata of every file in each unlocked launcher session folder whose
scope is not loaded, until the folder is removed. There is no size or count limit: slots in use stay warm. Stale worktree registrations of
removed slots stay in their repository until `git worktree prune` or Git's own expiry; the next
lease of the slot replaces its own.

To roll back, stop current sessions, remove their pool with the procedure above, check out the earlier commit in this clone (the `SOURCE` file in the method folder names the commit an install came from) and rerun setup for each
project with those same arguments.

With separate roots, setup retains existing private project records during upgrades and rollback. Keep topic
links, instructions for when to follow them and dated corrections in the startup goals
or knowledge, even for older entries. Link active corrections to their dated originals before replacing stale guidance. Before resuming
under either version, check the routes from those files. If a required topic is missing,
pause the affected work until it is recovered. If a later decision supersedes a procedure,
follow the correction within its stated scope. Rolling back the method does not restore
an earlier permission.

To remove the method from a project, remove its generated `AGENTS.md` and
`.claude/agents/builder.md`, the `/.claude/agents/builder.md` line from Git's `info/exclude`, and any
`@AGENTS.md` line you added. Once no project uses the shared method folder and no session is
running, remove the method folder and delete only the session folder `<cache>/am/` from the
cache. Remove each repository pool using the procedure above too. Private records stay unless
you delete them.

## Platforms

Setup is tested on Linux. macOS and WSL2 should work but are untested; WSL1 is not supported.
Launching any role requires Linux with `/proc/self/fd` and support for flock and open file
description locks. Waiting uses `/proc/locks`. All verifiers use `prctl` and
`/proc/<pid>/task/<pid>/children` for descendant supervision.
Pressure and I/O statistics are optional.
Without `systemd-run`, launcher sessions run without a scope and use process-group cleanup.
