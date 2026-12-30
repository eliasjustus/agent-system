#!/usr/bin/env python3
"""Install the method and a project's entry files. Python 3.13+."""
import sys

if sys.version_info < (3, 13):
    sys.exit("Agent System setup requires Python 3.13 or newer.")

import argparse
import difflib
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import unicodedata


ROOT = Path(__file__).resolve().parents[1]
BUILDER_FRONT_MATTER = ("---\nname: builder\ndescription: Implements one bounded assignment from the "
                        "orchestrator's brief; never judges its own work\n")
# How every version began the entry and the launcher it installed.
INSTALLED_OPENINGS = {"AGENTS.md": b"<!-- Agent System entry for project ",
                      "run.py": b'#!/usr/bin/env python3\n"""Run one builder, investigator or isolated review session.'}


def git(repo, *args):
    return subprocess.check_output(["git", "--no-optional-locks", "-C", str(repo), *args],
                                   text=True).strip()


def display(path):
    return "~/" + str(path.relative_to(Path.home())) if path.is_relative_to(Path.home()) else str(path)


def tree(path):
    if not path.is_dir():
        return None
    contents = {}
    for entry in path.rglob("*"):
        info = entry.lstat()
        if stat.S_ISREG(info.st_mode):
            value = entry.read_bytes()
        else:
            value = None if stat.S_ISDIR(info.st_mode) else info.st_mode
        contents[str(entry.relative_to(path))] = value
    return contents


def read_regular(path, size, *, single_link=False):
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or (single_link and info.st_nlink != 1):
            return b""
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            current = os.fstat(stream.fileno())
            if os.path.samestat(info, current) and (not single_link or current.st_nlink == 1):
                return stream.read(size)
    except OSError:
        pass
    return b""


def installed_method(path):
    # Bound the read even for a foreign file. A generated SOURCE holds a Git ID,
    # dirty flag and one absolute checkout path.
    limit = 8192
    source = read_regular(path / "SOURCE", limit + 1)
    return (len(source) <= limit
            and re.fullmatch(rb"Commit: (?:[0-9a-f]{40}|[0-9a-f]{64})\nDirty: (?:yes|no)\nPath: /[^\n\0]*\n",
                             source) is not None
            and all(read_regular(path / name, len(opening)) == opening
                    for name, opening in INSTALLED_OPENINGS.items()))


def diff(path, old, new):
    for line in difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                     fromfile=str(path), tofile=str(path)):
        sys.stdout.write(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")


def without_metadata(text):
    first, separator, body = text.partition("\n")
    return re.sub(r" (?:Method commit: [0-9a-f]{12}(?:-dirty)?|Checksum: [0-9a-f]{12})\.",
                  "", first) + separator + body


def existing_prefix(path):
    """Let the filesystem identify the deepest existing ancestor."""
    missing = []
    for candidate in (path, *path.parents):
        try:
            return candidate.stat(), tuple(reversed(missing))
        except FileNotFoundError:
            # Canonical caseless matching needs combining marks ordered before folding.
            name = unicodedata.normalize("NFD", candidate.name)
            missing.append(unicodedata.normalize("NFD", name.casefold()))
    raise FileNotFoundError(path)


def contains(parent, path):
    if path.is_relative_to(parent):
        return True
    identity, tail = existing_prefix(parent)
    if tail:
        # Only compare uncertain spellings below the same existing directory.
        # An existing sibling and a missing name are demonstrably distinct.
        anchor, suffix = existing_prefix(path)
        return os.path.samestat(identity, anchor) and tail == suffix[:len(tail)]
    for candidate in (path, *path.parents):
        try:
            if os.path.samestat(identity, candidate.stat()):
                return True
        except FileNotFoundError:
            continue
    return False


def traverses_method(path, method_identity):
    """An intermediate link or directory can disappear even if the target survives."""
    current = Path(path.anchor)
    pending = list(reversed(path.parts[1:]))
    links = 0
    while pending:
        part = pending.pop()
        if part == "..":
            current = current.parent
            continue
        entry = current / part
        try:
            info = entry.lstat()
        except FileNotFoundError:
            # Like non-strict resolve(), allow a later .. to return to existing paths.
            current = entry
            continue
        if os.path.samestat(info, method_identity):
            return True
        if stat.S_ISLNK(info.st_mode):
            links += 1
            if links > 40:
                raise ValueError(f"Too many links in record path: {path}")
            target = entry.readlink()
            if target.is_absolute():
                current = Path(target.anchor)
            pending.extend(reversed(target.parts[1:] if target.is_absolute() else target.parts))
        else:
            current = entry
    return False


def overlaps_records(method, private_path, private):
    """Check record roots and top-level destinations, including linked project folders."""
    try:
        method_identity = method.stat()
    except FileNotFoundError:
        method_identity = None

    def overlaps(path):
        if method_identity and traverses_method(path, method_identity):
            return True
        dest = path.resolve()
        return contains(method, dest) or contains(dest, method)

    # Check the supplied route, then enumerate the exact root used for writes.
    # A missing component followed by .. can make the original path unlistable.
    if method_identity and traverses_method(private_path, method_identity):
        return True
    if overlaps(private):
        return True
    projects = private / "projects"
    if overlaps(projects):
        return True
    roots = [private / "user"]
    if projects.is_dir():
        roots.extend(p for p in projects.iterdir() if p.is_dir() or p.is_symlink())
    for root in roots:
        if overlaps(root):
            return True
        if root.is_dir():
            for child in root.iterdir():
                if child.is_symlink() and overlaps(child):
                    return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--private", default="~/dev/agent-private")
    parser.add_argument("--method", default="~/.local/share/agent-method")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    # A hook or a shell can export GIT_DIR and the like, which take precedence over -C.
    for key in subprocess.check_output(["git", "rev-parse", "--local-env-vars"], text=True).split():
        os.environ.pop(key, None)
    project = Path(args.project).expanduser().resolve()
    private_path = Path(args.private).expanduser().absolute()
    private = private_path.resolve()
    if not re.fullmatch(r"[\w.-]+", args.id) or args.id in (".", ".."):
        parser.error("--id must be a single project directory name")
    method = Path(args.method).expanduser().resolve()
    agents = (project / ".claude/agents").resolve()
    if (ROOT.is_relative_to(method) or method.is_relative_to(ROOT)
            or project.is_relative_to(method) or overlaps_records(method, private_path, private)
            or agents.is_relative_to(method) or method.is_relative_to(agents)):
        parser.error("method replacement would overlap source, project, private or builder definition files")
    if os.path.lexists(method):
        mode = method.lstat().st_mode
        if not stat.S_ISDIR(mode):
            kind = "file" if stat.S_ISREG(mode) else "non-directory entry"
            print(f"Refused method {method}: existing {kind}.", file=sys.stderr)
            return 1
        if any(method.iterdir()) and not installed_method(method):
            print(f"Refused method {method}: nonempty directory without the files of an earlier install "
                  "(its SOURCE, and the entry and launcher it wrote).", file=sys.stderr)
            return 1
    entry = project / "AGENTS.md"
    if os.path.lexists(entry):
        info = entry.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            print(f"Refused {entry}: a link, a file with more than one hard link or not a file, so writing "
                  "it could change something else. Replace it with a file of its own.", file=sys.stderr)
            return 1
    if entry.exists() and "Agent System entry" not in entry.read_text(encoding="utf-8").split("\n", 1)[0] and not args.force:
        print(f"Refused foreign {entry}; use --force to replace it.", file=sys.stderr)
        return 1
    claude = project / "CLAUDE.md"
    if claude.exists() and "@AGENTS.md" not in claude.read_text(encoding="utf-8").splitlines():
        print(f"Warning: Claude Code may not load AGENTS.md; add a line @AGENTS.md to {claude}.",
              file=sys.stderr)
    # Resolve repository metadata before making any changes.
    exclude = Path(git(project, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude"))
    tracked = subprocess.run(["git", "-C", str(project), "ls-files", "--error-unmatch",
                              "--", ".claude/agents/builder.md"], capture_output=True).returncode == 0
    source = git(ROOT, "rev-parse", "HEAD")
    dirty = bool(git(ROOT, "status", "--porcelain"))
    replacements = {"{{METHOD}}": display(method), "{{PRIVATE}}": display(private)}

    def fill(text, project_id=False):
        for key, value in replacements.items():
            text = text.replace(key, value)
        return text.replace("{{PROJECT}}", args.id) if project_id else text

    content = fill((ROOT / "product/AGENTS.md").read_text(encoding="utf-8"), True)
    first, separator, body = content.partition("\n")
    checksum = hashlib.sha256(body.encode("utf-8")).hexdigest()[:12]
    content = (first.removesuffix(" -->")
               + f" Method commit: {source[:12]}{'-dirty' if dirty else ''}. Checksum: {checksum}. -->"
               + separator + body)
    edited = False
    stored_checksum = None
    if entry.exists():
        old = entry.read_bytes()
        old_first_line, _, old_body = old.partition(b"\n")
        stored_checksum = re.search(rb" Checksum: ([^. ]+)\.", old_first_line)
        edited = bool(stored_checksum and stored_checksum[1]
                      != hashlib.sha256(old_body).hexdigest()[:12].encode("utf-8"))
        if edited and not args.force:
            diff(entry, old.decode("utf-8"), content)
            print(f"Refused {entry}: edited by hand; use --force to replace it.", file=sys.stderr)
            return 1

    def write(path, content, keep=False):
        old = ""
        if path.exists():
            if not keep:
                old = path.read_text(encoding="utf-8", errors="backslashreplace")
            if keep or old == content:
                print(f"Kept {path}")
                return
        print(f"{'Would write' if args.dry_run else 'Wrote'} {path}")
        if args.dry_run:
            diff(path, old, content)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

    def directory(path):
        print(f"{'Kept' if path.is_dir() else 'Would create' if args.dry_run else 'Created'} {path}/")
        if not args.dry_run:
            path.mkdir(parents=True, exist_ok=True)

    builder = (BUILDER_FRONT_MATTER
               + f"model: {os.environ.get('AGENT_CLAUDE_MODEL') or 'claude-opus-5-6'}\n---\n"
               + fill((ROOT / "product/roles/builder.md").read_text(encoding="utf-8")))
    installed = tree(ROOT / "product")
    installed = {name: fill(data.decode("utf-8")).encode("utf-8") if name.endswith(".md") else data
                 for name, data in installed.items()}
    installed["run.py"] = (ROOT / "scripts/run.py").read_text(encoding="utf-8").replace(
        'DEFAULT_PRIVATE = "~/dev/agent-private"  # Set by setup.',
        f"DEFAULT_PRIVATE = {str(private)!r}  # Set by setup.").encode("utf-8")
    installed["claude-builder.md"] = builder.encode("utf-8")
    installed["SOURCE"] = f"Commit: {source}\nDirty: {'yes' if dirty else 'no'}\nPath: {ROOT}\n".encode("utf-8")
    previous = tree(method)
    if previous == installed:
        print(f"Kept method {method}")
    else:
        print(f"{'Would replace' if args.dry_run else 'Installing'} method {method}")
        if args.dry_run:
            previous = previous or {}
            for name in sorted(previous.keys() | installed.keys()):
                if previous.get(name) is None and installed.get(name) is None:
                    continue
                if name not in previous:
                    print(f"A {method / name}")
                elif name not in installed:
                    print(f"D {method / name}")
                elif previous[name] != installed[name]:
                    print(f"M {method / name}")
        else:
            method.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=f".{method.name}-", dir=method.parent) as temp:
                stage, backup = Path(temp) / "new", Path(temp) / "old"
                shutil.copytree(ROOT / "product", stage)
                shutil.copy2(ROOT / "scripts/run.py", stage / "run.py")
                for name, data in installed.items():
                    if data is not None:
                        (stage / name).write_bytes(data)
                if method.exists():
                    method.rename(backup)
                try:
                    stage.rename(method)
                except OSError:
                    if backup.exists():
                        backup.rename(method)
                    raise
    write(entry, content, keep=bool(stored_checksum) and not edited
          and without_metadata(entry.read_text(encoding="utf-8")) == without_metadata(content))
    project_private = private / "projects" / args.id
    for name in ("tasks", "findings"):
        directory(project_private / name)
    parts = re.split(r"(?m)^=== file: (.+)\n", (ROOT / "product/templates/project.md").read_text(encoding="utf-8"))
    for name, body in zip(parts[1::2], parts[2::2]):
        if name not in ("goals.md", "knowledge.md", "checks.md"):
            raise ValueError(f"Unexpected project template file: {name}")
        write(project_private / name, fill(body, True), keep=True)
    write(private / "user/preferences.md", fill((ROOT / "product/templates/preferences.md").read_text(encoding="utf-8")), keep=True)
    builder_path = project / ".claude/agents/builder.md"
    if os.path.lexists(builder_path):
        # Generated: the whole front matter setup writes, with any model and any body.
        existing = read_regular(builder_path, -1, single_link=True)
        if not re.match(re.escape(BUILDER_FRONT_MATTER.encode("utf-8")) + rb"model: [^\n]*\n---\n",
                        existing.replace(b"\r\n", b"\n").replace(b"\r", b"\n")):
            print(f"Kept {builder_path} (project-owned builder definition).")
            return 0
    write(builder_path, builder)
    if not tracked:
        existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
        pattern = "/.claude/agents/builder.md"
        if pattern not in existing.splitlines():
            line = ("\n" if existing and not existing.endswith("\n") else "") + pattern + "\n"
            if args.dry_run:
                write(exclude, existing + line)
            else:
                # Only append: the other lines are the user's and must survive a failed write.
                exclude.parent.mkdir(parents=True, exist_ok=True)
                size = exclude.stat().st_size if exclude.exists() else 0
                try:
                    with exclude.open("a", encoding="utf-8") as stream:
                        stream.write(line)
                except OSError:
                    os.truncate(exclude, size)  # part of the line could be a wider pattern
                    raise
                print(f"Wrote {exclude}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Setup failed: {error}", file=sys.stderr)
        sys.exit(1)
