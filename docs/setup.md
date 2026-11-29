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
`.claude/agents/builder.md`, and excludes the generated builder from Git unless already tracked.
It creates private project records and user preferences under the default `~/dev/agent-private`,
preserving existing private files. Use `--dry-run` to preview changes. A foreign or hand-edited
`AGENTS.md` requires `--force` to replace; inspect the diff before doing so.

You can choose paths with `--private /path/to/private` and `--method /path/to/method`. Use one
private root per method install: reinstalling with another `--private` changes the installed
launcher's default for every project using that install. An explicit launcher `--private` overrides
that default.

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

Include your custom `--private` and `--method` on both commands if you used them. Private records
are kept. Upgrading creates pool slots lazily; existing session caches need no migration.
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
  its temporary folder. This includes a folder a result header names as kept after a failed save
  or stop: copy what you need from it within 14 days.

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

To remove the method from a project, remove its generated `AGENTS.md` and
`.claude/agents/builder.md`, the `/.claude/agents/builder.md` line from Git's `info/exclude`, and any
`@AGENTS.md` line you added. Once no project uses the shared method folder and no session is
running, remove the method folder and delete only the session folder `<cache>/am/` from the
cache. Remove each repository pool using the procedure above too. Private records stay unless
you delete them.

## Platforms

Setup is tested on Linux. macOS and WSL2 should work but are untested; WSL1 is not supported.
Verifiers require Linux because their lease guard uses `prctl`.
Without `systemd-run`, launcher sessions run without a scope and use process-group cleanup.
