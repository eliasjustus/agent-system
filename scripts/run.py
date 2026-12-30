#!/usr/bin/env python3
"""Run one builder, investigator or isolated review session. Python 3.13+."""
import sys

if sys.version_info < (3, 13):
    sys.exit("Agent System launcher requires Python 3.13 or newer.")

import argparse
from collections import deque
from contextlib import ExitStack
from datetime import date, datetime, timezone
from functools import partial
import errno
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import stat
import subprocess
import tempfile
import time
import tomllib
import unicodedata


DEFAULT_PRIVATE = "~/dev/agent-private"  # Set by setup.
POOL_SLOTS = 5
POOL_USES = 20
SESSION_MEMORY_MAX = "16G"  # systemd MemoryMax of each session scope, plus a quarter of it as swap.
# Unused launcher storage is removed by later launches: slots after their last lease,
# session folders after their last activity (a kept one may hold an unsaved answer).
POOL_RETENTION_DAYS = 7
SESSION_RETENTION_DAYS = 14
# Provisional admission thresholds; free-space limits are bytes, swap is percent.
ADMISSION_DEFAULTS = {
    "MEMORY_SOME": 5, "MEMORY_FULL": 2, "IO_FULL": 10,
    "MEM_AVAILABLE": 8 * 1024**3, "SWAP_FREE": 10,
    "CGROUP_HEADROOM": 4 * 1024**3, "MAX_WAIT": 1800,
}
# A repository's hooks can lie in its work tree, where an agent may write. They must never run here,
# outside the agent's sandbox.
GIT_CONFIG = ("-c", "core.fsmonitor=false", "-c", "core.splitIndex=false", "-c", "core.hooksPath=/dev/null")
CHECKOUT_CONFIG = ("-c", "core.sparseCheckout=false", "-c", "core.sparseCheckoutCone=false",
                   "-c", "index.sparse=false", "-c", "core.untrackedCache=false",
                   "-c", "submodule.recurse=false")
BUILD_INPUTS = {
    "package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml",
    "Cargo.lock", "Gemfile.lock", "composer.lock", "flake.lock",
    "bun.lock", "bun.lockb", "go.mod", "go.sum", "uv.lock", "poetry.lock", "Pipfile.lock",
    "pdm.lock", "pylock.toml", "gradle-wrapper.properties",
    ".nvmrc", ".node-version", ".tool-versions", ".python-version",
    "pyproject.toml", "setup.py", "setup.cfg",
}

# This supervisor, outside systemd-run, owns the inherited leases. Linux's
# subreaper keeps even double-forked children attached to it if the launcher dies.
# Do not pass the descriptors to the agent: programs routinely close extra fds.
LEASE_GUARD = r'''
import ctypes, os, runpy, signal, subprocess, sys
launcher = int(sys.argv[4])
helpers = runpy.run_path(sys.argv[1])
libc = ctypes.CDLL(None, use_errno=True)
if libc.prctl(36, 1, 0, 0, 0):
    raise OSError(ctypes.get_errno(), "cannot become lease subreaper")
code = 143
stopping = False
def interrupted(signum, frame):
    global stopping
    if not stopping:
        stopping = True
        raise SystemExit(128 + signum)
for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
    signal.signal(sig, interrupted)
def kill_children(pid):
    try:
        children = open(f"/proc/{pid}/task/{pid}/children").read().split()
    except OSError as error:
        helpers["diagnostic"](f"Warning: cannot list lease guard children for {pid}: {error}")
        return
    for child in children:
        kill_children(int(child))
        try:
            os.kill(int(child), signal.SIGKILL)
        except ProcessLookupError:
            pass
try:
    # Arrange this after installing handlers, then close the race where the
    # launcher died before prctl. Scope membership does not change ancestry.
    if libc.prctl(1, signal.SIGTERM, 0, 0, 0):
        raise OSError(ctypes.get_errno(), "cannot watch launcher death")
    if os.getppid() != launcher:
        raise SystemExit(143)
    process = subprocess.Popen(sys.argv[5:])
    code = process.wait()
finally:
    stopping = True
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, signal.SIG_IGN)
    # Reap orphaned descendants too. Repeat because killing a child may adopt
    # its children. The locks stay held until there are no children left.
    while True:
        kill_children(os.getpid())
        try:
            os.waitpid(-1, 0)
        except ChildProcessError:
            break
    if os.getppid() != launcher:
        import pathlib, shutil
        helpers["cleanup_worktrees"](pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3]))
        shutil.rmtree(sys.argv[3], ignore_errors=True)
sys.exit(code if code >= 0 else 128 - code)
'''


def git(repo, *args, env=None, input=None, text=True, pass_fds=()):
    result = subprocess.check_output(["git", "--no-optional-locks", "-C", str(repo), *GIT_CONFIG, *args],
                                     env=env, input=input, text=text, pass_fds=pass_fds)
    return result.strip() if text else result.rstrip(b"\n")


def utc():
    return datetime.now(timezone.utc).isoformat()


# Mesa's vendor file for glvnd, the GL dispatch used by Linux distributions.
MESA_EGL_VENDOR = "/usr/share/glvnd/egl_vendor.d/50_mesa.json"


def software_graphics():
    """Environment for Codex roles. Codex's Linux sandbox shows no GPU device, so a GPU vendor
    picked by glvnd fails there: NVIDIA's EGL crashes Xvfb at start-up (a core dump each time)
    and its GLX client rejects contexts. Mesa renders in software instead."""
    if not sys.platform.startswith("linux") or not os.path.isfile(MESA_EGL_VENDOR):
        return {}
    return {"__EGL_VENDOR_LIBRARY_FILENAMES": MESA_EGL_VENDOR, "__GLX_VENDOR_LIBRARY_NAME": "mesa"}


def write_bytes():
    try:
        values = dict(line.split(":") for line in Path("/proc/self/io").read_text().splitlines())
        return int(values["write_bytes"])
    except (OSError, ValueError, KeyError, UnicodeError):
        return None


CLEANUP_FAILURES = None


def diagnostic(message, *, end="\n"):
    if sys.stderr is None:
        return False
    contents = message if isinstance(message, bytes) else str(message).encode("utf-8", errors="backslashreplace")
    try:
        remaining = memoryview(contents + end.encode())
        while remaining:
            remaining = remaining[os.write(sys.stderr.fileno(), remaining):]
    except (OSError, ValueError):
        return False
    return True


def header_value(value):
    rendered = "".join(char if char.isascii() and char.isprintable() else ascii(char)[1:-1]
                       for char in str(value))
    # Keep all launcher fields, including a refusal's Result, within the 64 KiB scan.
    return rendered if len(rendered) <= 4096 else rendered[:4093] + "..."


def agents_slice():
    try:
        own = Path("/proc/self/cgroup").read_text()
    except (OSError, UnicodeError):
        own = ""
    cgroup = re.search(r"(/user\.slice/user-\d+\.slice/user@\d+\.service)(?:/|$)", own)
    service = (cgroup[1] if cgroup else
               f"/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service")
    return "/sys/fs/cgroup" + service + "/agents.slice/"


def wait_for_room():
    """Wait without owning checkout resources; missing readings do not block."""
    def number(value):
        parsed = float(value)
        if not math.isfinite(parsed) or parsed < 0:
            raise ValueError("not a finite nonnegative number")
        return parsed

    limits = {}
    for name, default in ADMISSION_DEFAULTS.items():
        try:
            limits[name] = number(os.environ.get("AGENT_ADMISSION_" + name, default))
        except ValueError:
            limits[name] = default

    def read(path):
        try:
            return Path(path).read_text()
        except (OSError, UnicodeError):
            return ""

    slice_path = agents_slice()
    started = time.monotonic()
    while True:
        readings = {}
        for resource, kind, name in (("memory", "some", "MEMORY_SOME"),
                                     ("memory", "full", "MEMORY_FULL"),
                                     ("io", "full", "IO_FULL")):
            for line in read("/proc/pressure/" + resource).splitlines():
                fields = line.split()
                if fields and fields[0] == kind:
                    try:
                        values = dict(field.split("=", 1) for field in fields[1:])
                        readings[name] = number(values["avg10"])
                    except (ValueError, KeyError):
                        pass
        memory = {}
        for line in read("/proc/meminfo").splitlines():
            fields = line.split()
            if len(fields) == 3 and fields[2] == "kB":
                try:
                    memory[fields[0].removesuffix(":")] = number(fields[1]) * 1024
                except ValueError:
                    pass
        if "MemAvailable" in memory:
            readings["MEM_AVAILABLE"] = memory["MemAvailable"]
        if memory.get("SwapTotal", 0) > 0 and "SwapFree" in memory:
            readings["SWAP_FREE"] = 100 * memory["SwapFree"] / memory["SwapTotal"]
        try:
            readings["CGROUP_HEADROOM"] = (number(read(slice_path + "memory.high"))
                                            - number(read(slice_path + "memory.current")))
        except ValueError:
            pass
        if not readings:
            return "Admission: unavailable"
        pressure = [f"{name}={value:g}" for name, value in readings.items()
                    if (value < limits[name] if name in ("MEM_AVAILABLE", "SWAP_FREE", "CGROUP_HEADROOM")
                        else value >= limits[name])]
        elapsed = time.monotonic() - started
        if not pressure:
            return f"Admission: waited {int(elapsed)} s"
        if elapsed >= limits["MAX_WAIT"]:
            return f"Admission: started under pressure after {int(elapsed)} s ({', '.join(pressure)})"
        time.sleep(min(10, limits["MAX_WAIT"] - elapsed))


def open_result(path, flags, mode):
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o666)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(f"non-regular result file: {path}")
        return os.fdopen(fd, mode)
    except BaseException:
        os.close(fd)
        raise


def wait_result(path):
    """Read a launcher header and, for completed agents, their first result."""
    with open_result(path, os.O_RDONLY, "rb") as stream:
        fields, remaining, last = {}, 65536, b""
        while remaining:
            line = stream.readline(remaining)
            remaining -= len(line)
            if line in (b"", b"\n", b"\r\n"):
                break
            last = line.rstrip(b"\r\n")
            key, separator, value = line.decode("utf-8").rstrip("\r\n").partition(": ")
            if separator:
                fields[key] = value
        if not remaining or not fields.get("Role") or "Start UTC" not in fields:
            raise ValueError("not a launcher result")
        start = datetime.fromisoformat(fields["Start UTC"])
        end = datetime.fromisoformat(fields["End UTC"]) if "Exit code" in fields else None
        if start.tzinfo is None or (end is not None and end.tzinfo is None):
            raise ValueError("launcher timestamps must include a timezone")
        code = int(fields["Exit code"]) if "Exit code" in fields else "unknown"
        result = fields.get("Result")
        if end is not None:
            if result is None:
                for line in stream:
                    if line.startswith(b"Result: "):
                        result = line.decode("utf-8").strip().removeprefix("Result: ")
                        break
            result = result or "completed"
        elif result != "running" or line != b"" or last != b"Result: running":
            raise ValueError("not a running launcher result")
    return result, code, start, end, fields.get("Cleanup")


def result_lock_held(path):
    """Inspect Linux's lock table without acquiring a lock, even briefly."""
    # A suffixless archive's stem is the live result's name. Archives never own a lock.
    if re.search(r"\.attempt-[1-9][0-9]*(?:\.[^.]*)?\Z", path.name):
        return False
    try:
        info = path.with_name(path.stem + ".lock").lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode):
        return False
    identity = os.major(info.st_dev), os.minor(info.st_dev), info.st_ino
    with open("/proc/locks") as locks:
        for line in locks.read().splitlines():
            fields = line.split()
            if len(fields) >= 6 and fields[1] in ("FLOCK", "OFDLCK"):
                major, minor, inode = fields[5].split(":")
                if (int(major, 16), int(minor, 16), int(inode)) == identity:
                    return True
    return False


def wait_sessions():
    parser = argparse.ArgumentParser(description="Wait for launcher session results without locking or writing.")
    parser.add_argument("--wait", nargs="+", required=True, type=Path, metavar="OUT")
    parser.add_argument("--any", action="store_true", help="return when any named session ends")
    parser.add_argument("--deadline-sec", type=float, metavar="N")
    args = parser.parse_args()
    if args.deadline_sec is not None and (not math.isfinite(args.deadline_sec) or args.deadline_sec < 0):
        parser.error("--deadline-sec must be finite and nonnegative")
    deadline = time.monotonic() + args.deadline_sec if args.deadline_sec is not None else None
    pending = dict.fromkeys(args.wait)
    misses = {}

    def read(path):
        try:
            target = path.expanduser()
            state = wait_result(target)
            if result_lock_held(target):
                misses.pop(path, None)
            else:
                if state[3] is None or state[4] == "pending":
                    # The launcher may have published its result just before unlocking.
                    state = wait_result(target)
                if state[3] is None or state[4] == "pending":
                    now = time.monotonic()
                    previous, count, since = misses.get(path, (None, 0, now))
                    count, since = (count + 1, since) if previous == state else (1, now)
                    misses[path] = (state, count, since)
                    # /proc/locks can miss a held lock while its entries change.
                    # Confirm across polls, including at least six seconds of absence.
                    if count >= 3 and now - since >= 6:
                        if state[3] is None:
                            return "killed", *state[1:]
                        return *state[:4], "unconfirmed"
                else:
                    misses.pop(path, None)
                    return state
            return "running", "unknown", state[2], None, None
        except (OSError, ValueError, KeyError, UnicodeError) as error:
            parser.error(f"Cannot wait for {path}: {error}")

    def report(path, state):
        result, code, start, end, cleanup = state
        duration = max(0, ((end or datetime.now(timezone.utc)) - start).total_seconds())
        note = " (cleanup unconfirmed)" if cleanup == "unconfirmed" else ""
        print(f"{path}: {result}, exit {code}, {duration:.1f} s{note}", flush=True)

    # Validate every input before reporting or waiting on any of them.
    states = {path: read(path) for path in pending}
    while True:
        ended = [path for path in pending if states[path][0] != "running" or states[path][3] is not None]
        for path in ended:
            report(path, states[path])
            del pending[path]
        if not pending:
            return 0
        expired = deadline is not None and time.monotonic() >= deadline
        if (args.any and ended) or expired:
            for path in pending:
                report(path, states[path])
            return 0 if args.any and ended else 3
        time.sleep(min(2, max(0, deadline - time.monotonic())) if deadline is not None else 2)
        states = {path: read(path) for path in pending}


def task_state_notice(name, text):
    """Report gaps in the record independently of the legacy open-state search."""
    path = f"tasks/{name}/task.md"
    # No record contents in notices. Escape control characters in folder names.
    label = path if path.isprintable() else repr(path)
    fields = re.finditer(r"^- State:(.*)$", text, re.M)
    first = next(fields, None)
    if first is None:
        return f"{label}: missing State"
    line = text.count("\n", 0, first.start()) + 1
    second = next(fields, None)
    if second:
        other = text.count("\n", 0, second.start()) + 1
        return f"{label}:{line}: multiple State lines (see also line {other})"
    value = first[1]
    if not value.strip():
        return f"{label}:{line}: empty State"
    if re.match(r" (active|awaiting|paused)(?=$|[\s:.,;(])", value):
        return None
    if re.match(r"(closed|done|complete|completed|delivered|finished)(?=$|[\s:.,;(])",
                value.strip(), re.I):
        return None
    return f"{label}:{line}: unrecognized State"


def open_tasks():
    """List a project's open task records, oldest first. Reads only."""
    parser = argparse.ArgumentParser(description="List open tasks by age, oldest first. Check stderr for uncertain records.")
    parser.add_argument("--open", required=True, type=Path, metavar="FOLDER", help="the project's private folder")
    tasks = parser.parse_args().open.expanduser() / "tasks"
    rows, notices, code = [], [], 0
    try:
        names = sorted(name for name in os.listdir(tasks) if not name.startswith("."))
    except OSError as error:
        parser.error(f"Cannot list {tasks}: {error}")
    for name in names:
        record = tasks / name / "task.md"
        try:
            text = record.read_text(encoding="utf-8", errors="replace")
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as error:
            diagnostic(f"Cannot read {record}: {error}")
            code = 1
            continue
        notice = task_state_notice(name, text)
        if notice:
            notices.append(notice)
        state = re.search(r"^- State: ((?:active|awaiting|paused).*)$", text, re.M)
        if state is None:
            continue
        created = (re.search(r"^<!-- task .*\bcreated (\d{4})-(\d\d)-(\d\d)\b", text, re.M)
                   or re.match(r"t-(\d{4})(\d\d)(\d\d)(?!\d)", name))
        try:
            age = (date.today() - date(*map(int, created.groups()))).days if created else None
        except ValueError:
            age = None
        rows.append((age, name, state[1].rstrip()))
    # A record without a date comes first: nobody knows how old it is.
    rows.sort(key=lambda row: (row[0] is not None, -(row[0] or 0)))
    sys.stdout.reconfigure(errors="backslashreplace")
    for age, name, state in rows:
        print(f"{'?' if age is None else age:>4} d  tasks/{name}/task.md: {state}")
    if notices:
        diagnostic("Check these records against latest events, ownership and stops before acting. "
                   "State alone never authorizes resumption.")
        for notice in notices:
            diagnostic(notice)
    elif not rows and code == 0:
        diagnostic(f"No open tasks in {tasks}")
    return code


def log_line():
    """Append one line to a record with the time read here, so that nobody types it."""
    text = " ".join(sys.argv[3].split()) if len(sys.argv) == 4 else ""
    if not text:
        diagnostic("Usage: run.py --log FILE TEXT, with FILE an existing record and TEXT one nonempty argument")
        return 2
    name = sys.argv[2]
    try:
        with open_result(Path(name).expanduser(), os.O_RDWR | os.O_APPEND, "r+b") as stream:
            end = stream.seek(0, os.SEEK_END)
            stream.seek(max(0, end - 1))
            gap = "" if stream.read(1) in (b"", b"\n") else "\n"
            line = f"- {datetime.now(timezone.utc):%Y-%m-%dT%H:%MZ} {text}"
            stream.write(f"{gap}{line}\n".encode("utf-8", errors="surrogateescape"))
    except OSError as error:
        diagnostic(f"Cannot write to {name}: {error}")
        return 2
    sys.stdout.reconfigure(errors="backslashreplace")
    print(line)
    return 0


def require_second_look(note):
    """The first check of a piece of work starts only after its builder looked for faults once more."""
    try:
        if stat.S_ISREG(note.lstat().st_mode):
            with open_result(note, os.O_RDONLY, "r") as stream:
                if any(chunk.strip() for chunk in iter(partial(stream.read, 65536), "")):
                    return
    except FileNotFoundError:
        pass
    except (OSError, UnicodeError) as error:
        diagnostic(f"Warning: cannot read second look {note}: {error}")
    raise ValueError(
        "no second look yet. Whoever built the work follows guides/second-look.md of the method now, by running things, "
        "and repairs what it finds. The owner commits the repairs and keeps the account of what was tried, found and "
        f"repaired as {note} (a regular file, not a symlink, non-empty). Then launch this check again.")


def verifier_round(out):
    count, newest = 0, 0
    decision = out.parent / "round-decision.md"
    # Read the preceding answer before claim() archives it or writes our marker.
    for path in out.parent.iterdir():
        if (path.name in (decision.name, "second-look.md") or path.name.endswith("-evidence") or ".saving-" in path.name
                or path.suffix in (".log", ".lock")):
            continue
        try:
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise OSError("not a regular, singly linked result file")
            with open_result(path, os.O_RDONLY, "rb") as stream:
                info = os.fstat(stream.fileno())
                if info.st_nlink != 1:
                    raise OSError("not a singly linked result file")
                fields, remaining = {}, 65536
                while remaining:
                    line = stream.readline(remaining)
                    remaining -= len(line)
                    if line in (b"", b"\n", b"\r\n"):
                        break
                    key, separator, value = line.rstrip(b"\r\n").partition(b": ")
                    if separator:
                        fields.setdefault(key, value)
                else:
                    raise OSError("header does not end within 65536 bytes")
            if fields.get(b"Role") == b"verifier" and fields.get(b"Result") != b"launch refused":
                count += 1
                newest = max(newest, info.st_mtime_ns)
        except OSError as error:
            diagnostic(f"Warning: cannot read round result {path}: {error}")
    if count == 0:
        require_second_look(out.parent / "second-look.md")
    if count < 2:
        return ""
    try:
        if stat.S_ISREG(decision.lstat().st_mode):
            with open_result(decision, os.O_RDONLY, "r") as stream:
                if (os.fstat(stream.fileno()).st_mtime_ns > newest
                        and any(chunk.strip() for chunk in iter(partial(stream.read, 65536), ""))):
                    return f"Round: {count + 1}; decision: round-decision.md\n"
    except FileNotFoundError:
        pass
    except (OSError, UnicodeError) as error:
        diagnostic(f"Warning: cannot read round decision {decision}: {error}")
    raise ValueError(
        f"{decision} must be a regular file (not a symlink), non-empty after stripping whitespace, "
        "and modified after the newest counted verifier result. Write one of: "
        "a re-scope or redesign after a second failed verification, with its reason, named in the delivery; "
        "a reproduced security or data-loss defect, or missing proof against one, with progress under guides/recovery.md, "
        "or a retry with its reason (environment, contention, flaky check).")


def cleanup_failed(what, error):
    if CLEANUP_FAILURES is not None:
        CLEANUP_FAILURES.append(header_value(f"{what}: {error}"))
    diagnostic(f"Cleanup failed: {what}: {error}")


def cleanup_step(what, action, *args, **kwargs):
    try:
        action(*args, **kwargs)
    except Exception as error:
        cleanup_failed(what, error)


def evidence_stage_prefix(stem):
    return ".saving-" + hashlib.sha256(os.fsencode(stem)).hexdigest() + "-"


def evidence_folder(source):
    # Where a reader finds retained evidence: the session folder when its evidence entry is not a folder.
    try:
        return source if stat.S_ISDIR(source.lstat().st_mode) else source.parent
    except OSError:
        return source.parent


def copy_single_link(source, destination):
    # Another name for this file may lie outside the session, so its contents may not be evidence.
    # Copy the opened file itself: the name could lead elsewhere by then.
    descriptor = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            # Not an OSError: copytree would collect it and copy the rest first.
            raise ValueError(f"file with more than one hard link, or replaced: {source}")
        shutil.copy2(f"/proc/self/fd/{descriptor}", destination)
    finally:
        os.close(descriptor)


def copy_evidence(source, destination):
    if not stat.S_ISDIR(source.lstat().st_mode):
        raise OSError(f"non-directory evidence: {source}")
    if not any(source.iterdir()):
        return 0

    omitted = 0

    def ignore_special(folder, names):
        nonlocal omitted
        special = []
        for name in names:
            mode = (Path(folder) / name).lstat().st_mode
            if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode) or stat.S_ISLNK(mode)):
                special.append(name)
        omitted += len(special)
        return special

    # Use a fixed-length name on the destination filesystem. The suffix keeps
    # files inside the private staging folder out of the session counts.
    stem = destination.name.removesuffix("-evidence")
    staging = tempfile.TemporaryDirectory(prefix=evidence_stage_prefix(stem), suffix="-evidence",
                                          dir=destination.parent)
    try:
        staged = Path(staging.name) / "copy"
        shutil.copytree(source, staged, symlinks=True, ignore=ignore_special,
                        copy_function=copy_single_link)
        if os.path.lexists(destination):
            raise FileExistsError(f"evidence destination appeared during the session: {destination}")
        staged.rename(destination)
    finally:
        # A staging folder that cannot be removed is a cleanup failure, not a failed copy.
        cleanup_step(f"evidence staging folder {staging.name}", staging.cleanup)
    return omitted


class ResultDestination:
    def __init__(self, args):
        requested = args.out.expanduser()
        self.out = requested.parent.resolve() / requested.name
        self.saved = None
        self.code = None
        self.rendered = None
        self.published = True
        self.marker = None
        self.pending_cleanup = False
        self.evidence_note = ""
        self.lock = None
        self.claimed = False
        self.finalizing = False
        self.signal_code = None
        self.spawning = False
        self.keep_session = False
        self.round_header = ""
        self.round_error = None
        mask = os.umask(0)
        os.umask(mask)
        self.mode = 0o666 & ~mask

    def claim(self, args):
        if self.out.name in ("round-decision.md", "second-look.md"):
            raise ValueError(f"--out must not replace {self.out.name}")
        if self.out == self.out.with_name(self.out.stem + ".lock"):
            raise ValueError("--out must differ from its stem lock path")
        if self.out == self.out.with_suffix(".log"):
            raise ValueError("--out must differ from its sibling .log path")
        if any(part in self.out.name for part in (".saving-", ".attempt-")):
            raise ValueError("--out name must not contain .saving- or .attempt-")
        if self.out.stem.endswith("-evidence"):
            raise ValueError("--out stem must not end in -evidence")
        if self.out.is_dir():
            raise ValueError("--out must not be an existing directory")
        self.out.parent.mkdir(parents=True, exist_ok=True)
        lockpath = self.out.with_name(self.out.stem + ".lock")
        self.lock = os.fdopen(os.open(lockpath, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW
                                      | os.O_NONBLOCK, 0o666), "a")
        directory_lock = None
        try:
            if not stat.S_ISREG(os.fstat(self.lock.fileno()).st_mode):
                raise OSError(f"non-regular result lock: {lockpath}")
            try:
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                # FLOCK entries disappear from /proc/locks in a child PID
                # namespace. Mirror ownership on the same open description
                # with a PID-independent lock. Both expire on the last close.
                # Linux struct flock starts with short l_type; zero the rest
                # (SEEK_SET, whole file, pid 0) including ABI-specific padding.
                whole = fcntl.F_WRLCK.to_bytes(2, sys.byteorder) + bytes(62)
                fcntl.fcntl(self.lock, fcntl.F_OFD_SETLK, whole)
            except BlockingIOError:
                raise BlockingIOError(f"another launcher owns {self.out}") from None
            if not os.path.samestat(os.fstat(self.lock.fileno()), lockpath.lstat()):
                raise OSError(f"result lock changed: {lockpath}")
            # Different stems share the round count. Hold the directory itself
            # until our marker is visible, including while archiving old results.
            directory_lock = os.open(self.out.parent, os.O_RDONLY | os.O_DIRECTORY)
            fcntl.flock(directory_lock, fcntl.LOCK_EX)
            self.start = utc()
            self.header = ((f"Role: {args.role}\n" if args.role is not None else "")
                           + f"Family: {args.family}\n"
                           f"Author family: {args.author_family or ''}\n"
                           f"Same-family reason: {header_value(args.same_family_reason or '')}\n"
                           f"Start UTC: {self.start}\n")
            # Under the stem lock, no writer of these temporary files is alive.
            for path in self.out.parent.iterdir():
                if (re.fullmatch(re.escape(self.out.stem) + r"\.saving-[a-z0-9_]{8}", path.name)
                        and not path.is_dir()):
                    path.unlink()
            if args.role == "verifier":
                try:
                    self.round_header = verifier_round(self.out)
                except ValueError as error:
                    self.round_error = error
            paths = (self.out, self.out.with_suffix(".log"),
                     self.out.with_name(self.out.stem + "-evidence"))
            # All launchers sharing these siblings hold the same stem lock.
            if any(os.path.lexists(path) for path in paths):
                number = 1
                while True:
                    stem = self.out.stem + f".attempt-{number}"
                    targets = tuple(self.out.with_name(stem + suffix)
                                    for suffix in (self.out.suffix, ".log", "-evidence"))
                    if any(os.path.lexists(path) for path in targets):
                        number += 1
                        continue
                    for path, target in zip(paths, targets):
                        if os.path.lexists(path):
                            path.rename(target)
                    break
            self.write(self.header.encode("utf-8", errors="backslashreplace") + b"Result: running\n")
            self.claimed = True
        except BaseException:
            if not self.claimed:
                self.lock.close()
            raise
        finally:
            if directory_lock is not None:
                os.close(directory_lock)

    def check_folder(self, create=False):
        # The folder was resolved at the start. An agent that can write around it may have put a link
        # there or above it. Neither write, create, remove nor read anything through that.
        if self.out.parent.resolve() != self.out.parent:
            raise OSError(f"results folder now leads elsewhere: {self.out.parent}")
        if create:
            self.out.parent.mkdir(parents=True, exist_ok=True)

    def write(self, contents):
        self.check_folder()
        # A sibling temporary file keeps replacement on the same filesystem.
        name = None
        marker = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.out.parent,
                                             prefix=self.out.stem + ".saving-", delete=False) as stream:
                name = stream.name
                if not self.claimed:
                    # Pin the marker's inode before publishing it. Reopen the held
                    # file read-only; the agent must never inherit this descriptor.
                    # A restrictive umask can leave the file unreadable until chmod.
                    os.fchmod(stream.fileno(), 0o600)
                    marker = os.open(f"/proc/self/fd/{stream.fileno()}", os.O_RDONLY | os.O_CLOEXEC)
                os.fchmod(stream.fileno(), self.mode)
                stream.write(contents)
            os.replace(name, self.out)
            name = None
            if self.marker is not None:
                os.close(self.marker)
            self.marker = marker
            marker = None
        finally:
            if marker is not None:
                os.close(marker)
            if name is not None:
                Path(name).unlink(missing_ok=True)

    def refused(self, reason, output=""):
        self.finalizing = True
        if self.saved is not None:
            return self.code
        self.write_terminal((self.header + f"Result: launch refused\nReason: {header_value(reason)}\n"
                             f"End UTC: {utc()}\nExit code: 2\n"
                             + ("\n" if output else "")).encode("utf-8", errors="backslashreplace"),
                            2, output.encode("utf-8", errors="backslashreplace"))
        diagnostic(reason)
        return 2

    def write_terminal(self, contents, code, answer=b""):
        self.finalizing = True
        if self.saved is not None:
            return
        header = contents.decode("utf-8")
        contents += answer
        try:
            self.write(contents)
        except Exception:
            try:
                # Replacement may fail while the already claimed file is writable.
                self.check_folder()
                with open_result(self.out, os.O_WRONLY, "wb") as stream:
                    info = os.fstat(stream.fileno())
                    if (info.st_nlink != 1 or self.marker is None
                            or not os.path.samestat(info, os.fstat(self.marker))):
                        raise OSError(f"result file changed: {self.out}")
                    os.ftruncate(stream.fileno(), 0)
                    stream.write(contents)
            except Exception as report_error:
                self.published = False
                # Remove only our stale running marker if neither write succeeds.
                try:
                    self.check_folder()
                    current = self.out.lstat()
                    if (self.marker is not None
                            and os.path.samestat(current, os.fstat(self.marker))):
                        self.out.unlink(missing_ok=True)
                    else:
                        diagnostic(f"Result path {self.out} holds a file the launcher does not own")
                except FileNotFoundError:
                    pass
                except Exception as remove_error:
                    diagnostic(f"Cannot remove stale result {self.out}: {remove_error}")
                diagnostic(f"Cannot record result in {self.out}: {report_error}")
                diagnostic(contents, end="")
        if self.marker is not None:
            os.close(self.marker)
            self.marker = None
        self.saved = (header, answer)
        self.code = code
        self.rendered = contents

    def cannot_save(self, error, answer, code=1):
        self.finalizing = True
        if self.saved is not None:
            cleanup_failed("answer saving", error)
            return self.code
        self.keep_session = True
        reason = f"failed: cannot save answer: {error}; answer left in {answer.parent}"
        contents = (self.header + f"Result: {header_value(reason)}\n"
                    f"Session folder: {header_value(answer.parent)}\n"
                    f"End UTC: {utc()}\nExit code: {code}\n").encode("utf-8", errors="backslashreplace")
        stopped = self.signal_code
        self.write_terminal(contents, code)
        if stopped is not None and not self.published:
            # No header could name the signal that ended the run. The exit status still does.
            self.code = stopped
        diagnostic(reason)
        return code

    def artifact(self, path):
        if not path.is_relative_to(self.out.parent):
            return False
        name = path.relative_to(self.out.parent).parts[0]
        return (name in (self.out.name, self.out.with_suffix(".log").name, "second-look.md",
                         self.out.stem + "-evidence", self.out.stem + ".lock")
                or name.startswith((self.out.stem + ".attempt-", self.out.stem + ".saving-"))
                or (name.startswith(".saving-")
                    and re.fullmatch(re.escape(evidence_stage_prefix(self.out.stem)) + r"[a-z0-9_]{8}-evidence",
                                     name) is not None))

    def save(self, header, answer, code):
        if self.saved is not None:
            return
        before, separator, after = header.rpartition("\nExit code:")
        evidence = f"\nEvidence: {header_value(self.evidence_note)}" if self.evidence_note else ""
        contents = (before + "\nCleanup: pending" + evidence + separator + after).encode(
            "utf-8", errors="backslashreplace") + answer
        self.write(contents)
        self.saved = (header, answer)
        self.code = code
        self.rendered = contents
        self.pending_cleanup = True

    def finish(self):
        if self.saved is not None and self.published:
            header, answer = self.saved
            failures = 0
            while True:
                status = ""
                if self.pending_cleanup or CLEANUP_FAILURES:
                    cleanup = "failed: " + "; ".join(CLEANUP_FAILURES) if CLEANUP_FAILURES else "ok"
                    status += f"\nCleanup: {header_value(cleanup)}"
                if self.evidence_note:
                    status += f"\nEvidence: {header_value(self.evidence_note)}"
                if self.signal_code is not None:
                    status += f"\nSignal: {self.signal_code - 128}"
                before, separator, after = header.rpartition("\nExit code:")
                contents = (before + status + separator + after).encode("utf-8", errors="backslashreplace") + answer
                if contents == self.rendered:
                    return
                try:
                    self.write(contents)
                    self.rendered = contents
                except Exception as report_error:
                    failures += 1
                    if failures == 2:
                        diagnostic(f"Cannot update cleanup status in {self.out}: {report_error}")
                        return
                    cleanup_failed("result finalization", report_error)


def registered_gitfile(admin):
    path = Path(os.fsdecode((admin / "gitdir").read_bytes().removesuffix(b"\n")))
    return Path(os.path.normpath(admin / path))


def cleanup_worktrees(repo, session, pass_fds=()):
    try:
        probe = subprocess.run(["git", "--no-optional-locks", "-C", str(repo), *GIT_CONFIG,
                                "rev-parse", "--is-inside-work-tree"],
                               text=True, capture_output=True, pass_fds=pass_fds)
        if probe.returncode or probe.stdout.strip() != "true":
            return
        run = partial(git, repo, pass_fds=pass_fds)
        entries = run("worktree", "list", "--porcelain", "-z", text=False).split(b"\0")
        for entry in entries:
            if not entry.startswith(b"worktree "):
                continue
            path = Path(os.path.normpath(os.fsdecode(entry.removeprefix(b"worktree "))))
            if not path.is_relative_to(session):
                continue
            try:
                run("worktree", "remove", "--force", "--force", str(path))
            except Exception as error:
                cleanup_failed(f"worktree remove {path}", error)
                if path.exists():
                    continue
                # A missing checkout may no longer be removable through Git. Remove
                # only its matching registration, including in a linked repository.
                try:
                    common = Path(os.fsdecode(run("rev-parse", "--git-common-dir", text=False)))
                    if not common.is_absolute():
                        common = repo / common
                    for admin in (common / "worktrees").iterdir():
                        try:
                            registered = registered_gitfile(admin)
                            if registered == path / ".git":
                                shutil.rmtree(admin)
                                break
                        except Exception as error:
                            cleanup_failed(f"worktree registration {admin / 'gitdir'}", error)
                except Exception as error:
                    cleanup_failed(f"worktree registration for {path}", error)
    except Exception as error:
        cleanup_failed(f"session worktrees under {session}", error)


def stop_session(unit, process, guarded=False):
    if unit:
        try:
            result = subprocess.run(["systemctl", "--user", "stop", unit],
                                    text=True, capture_output=True)
            gone = f"unit {unit} not loaded" in result.stderr.lower()
            if result.returncode and not gone:
                cleanup_failed(f"scope {unit}", result.stderr.strip() or f"exit {result.returncode}")
        except Exception as error:
            cleanup_failed(f"scope {unit}", error)
    if process is not None and guarded and process.poll() is None:
        try:
            process.terminate()  # The supervisor stops and reaps all descendants.
        except ProcessLookupError:
            pass
        except Exception as error:
            cleanup_failed(f"lease guard {process.pid}", error)
        cleanup_step(f"wait for process {process.pid}", process.wait)
    if process is not None and (not unit or process.poll() is None):
        try:
            # A killed guard cannot reap its children. Without a scope, also
            # stop its process group, even when the guard has already exited.
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except Exception as error:
            cleanup_failed(f"process group {process.pid}", error)
    if process is not None:
        cleanup_step(f"wait for process {process.pid}", process.wait)


def interrupted(signum, frame):
    raise KeyboardInterrupt(signum)


# For every Codex role: connected apps can act in the user's accounts, whatever sign-ins are hidden.
# Discovery needs these too: disabling a plugin's server by name in a session without plugins is a
# configuration error that ends it.
CODEX_NO_APPS = ("--disable", "plugins", "--disable", "apps")


def discover_servers(executable, cwd, env, timeout, log, result):
    process = None
    try:
        result.spawning = True
        try:
            process = subprocess.Popen([executable, "mcp", "list", "--json", *CODEX_NO_APPS], cwd=cwd, env=env,
                                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=log, start_new_session=True)
        finally:
            result.spawning = False
        if result.signal_code is not None:
            raise KeyboardInterrupt(result.signal_code - 128)
        stdout, _ = process.communicate(timeout=timeout)
        if process.returncode:
            return [], f"discovery exited {process.returncode}"
        try:
            servers = json.loads(stdout)
        except (ValueError, UnicodeError):
            return [], "discovery returned invalid JSON"
        if not isinstance(servers, list) or any(
                not isinstance(server, dict) or not isinstance(server.get("name"), str)
                or not isinstance(server.get("enabled"), bool) for server in servers):
            return [], "discovery returned an invalid server list"
        return [server["name"] for server in servers if server["enabled"]], ""
    except subprocess.TimeoutExpired:
        return [], f"discovery timed out after {timeout:g} seconds"
    except (OSError, UnicodeError) as error:
        return [], f"discovery failed: {error}"
    finally:
        stop_session("", process)


def pin_checkout(work, pass_fds):
    """Remember identities before the verifier can replace checkout paths."""
    admin = Path(git(work, "rev-parse", "--absolute-git-dir", pass_fds=pass_fds))
    paths = [work, work / ".git", admin, admin / "gitdir", admin / "commondir"]
    tracked = git(work, *CHECKOUT_CONFIG, "ls-files", "-z", text=False, pass_fds=pass_fds).split(b"\0")
    parents = {parent for raw in tracked if raw
               for parent in (work / os.fsdecode(raw)).parents if parent.is_relative_to(work)}
    paths.extend(sorted(parents - {work}, key=lambda path: len(path.parts)))
    identities = [(path, path.lstat()) for path in paths]
    registration = [(path, path.read_bytes()) for path in paths[1:5] if path != admin]
    return admin, identities, registration


def check_verifier_source(work, commit, pinned, pass_fds):
    """Read each pinned checkout before resetting or releasing it; never repair it."""
    changed = set()
    untracked = []
    try:
        admin, identities, registration = pinned
        for path, previous in identities:
            try:
                current = path.lstat()
            except (FileNotFoundError, NotADirectoryError):
                return "changed", [str(path)], untracked
            if (not os.path.samestat(previous, current)
                    or stat.S_IFMT(previous.st_mode) != stat.S_IFMT(current.st_mode)
                    or (stat.S_ISREG(current.st_mode) and current.st_nlink != 1)):
                # Stop before Git or the content checker could follow a substituted parent.
                return "changed", [str(path)], untracked
        for path, contents in registration:
            with open_result(path, os.O_RDONLY, "rb") as stream:
                if stream.read() != contents:
                    return "changed", [str(path)], untracked
        for name in ("HEAD", "index"):
            path = admin / name
            try:
                info = path.lstat()
            except FileNotFoundError:
                if name == "HEAD":  # Reftable stores HEAD in its tables.
                    continue
                return "changed", [str(path)], untracked
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                return "changed", [str(path)], untracked
        run = partial(git, work, *CHECKOUT_CONFIG, pass_fds=pass_fds)
        if (run("rev-parse", "HEAD") != commit
                or run("rev-parse", "--abbrev-ref", "HEAD") != "HEAD"):
            changed.add(".git/HEAD")
        changed.update(os.fsdecode(raw) for raw in run(
            "diff", "--cached", "--no-renames", "--name-only", "-z", commit,
            text=False).split(b"\0") if raw)
        changed.update(os.fsdecode(entry[2:]) for entry in run(
            "ls-files", "-v", "-z", text=False).split(b"\0")
            if entry and (entry[:1] == b"S" or entry[:1].islower()))
        stages = [entry.split(b"\t", 1) for entry in run(
            "ls-files", "--stage", "-z", text=False).split(b"\0") if entry]
        conflicts = [path for info, path in stages if info.split()[2] != b"0"]
        if conflicts:
            changed.update(os.fsdecode(raw) for raw in conflicts)
            return "changed", sorted(changed), untracked
        paths = [raw for raw in run("ls-files", "-z", text=False).split(b"\0") if raw]
        # New index entries also need a parent check before any content is read.
        check_checkout_parents(work, paths)
        mismatches = checkout_mismatches(work, pass_fds)
        changed.update(os.fsdecode(raw) for raw in mismatches)
        gitlinks = {path for info, path in stages if info.startswith(b"160000 ")}
        if gitlinks.intersection(mismatches):
            return "changed", sorted(changed), untracked
        status = run("status", "--porcelain=v2", "-z", "--ignored=no", "--untracked-files=all",
                     "--ignore-submodules=none", text=False).split(b"\0")
        for entry in status:
            if entry.startswith(b"? "):
                untracked.append(os.fsdecode(entry[2:]))
            elif entry.startswith((b"1 ", b"2 ", b"u ")) and (
                    entry.split(b" ", 3)[2] != b"N..." or b"160000" in entry.split(b" ")[3:7]):
                changed.add(os.fsdecode(entry.split(b" ", {b"1": 8, b"2": 9, b"u": 10}[entry[:1]])[-1]))
        # HEAD and submodule checks above cover check_checkout's allocation
        # requirements; untracked verifier output is reported without failing.
        return ("changed" if changed else "unchanged"), sorted(changed), untracked
    except Exception as error:
        return "unconfirmed", [str(error) or type(error).__name__], untracked


def check_entries(repo, method, private):
    entry = repo / "AGENTS.md"
    path = entry
    try:
        if not entry.is_file():
            return
        first, _, body = entry.read_text(encoding="utf-8", newline="").partition("\n")
        match = re.match(r"<!-- Agent System entry for project ([\w.-]+)\.", first)
        if not match:
            return
        project_id = match[1]
        installed = method.expanduser().resolve()
        path = installed / "AGENTS.md"
        if not path.is_file():
            raise FileNotFoundError(f"missing {path}")
        expected = path.read_text(encoding="utf-8", newline="").replace("{{PROJECT}}", project_id).partition("\n")[2]
        differences = [entry] if body != expected else []
        path = installed / "SOURCE"
        source = path.read_text(encoding="utf-8") if path.is_file() else ""
        source_path = next((line.removeprefix("Path: ") for line in source.splitlines()
                            if line.startswith("Path: ")), "")
        setup = str(Path(source_path) / "scripts/setup.py") if source_path else "setup.py"
        command = shlex.join(["python3", setup, "--project", str(repo), "--id", project_id,
                              "--method", str(method), "--private", private, "--dry-run"])
        path = repo / ".claude/agents/builder.md"
        if path.is_file():
            builder = path
            actual = path.read_text(encoding="utf-8", newline="")
            path = installed / "claude-builder.md"
            if path.is_file() and actual != path.read_text(encoding="utf-8", newline=""):
                differences.append(builder)
    except (OSError, ValueError) as error:
        diagnostic(f"Warning: cannot check {path}: {error}")
        return
    for path in differences:
        diagnostic(f"Warning: {path} differs from the installed method; see {command}")


def project_file(repo, private, name, newline=None):
    """Read a file of this repository's project in the private records without following links
    out of the project folder: its path and contents, or None when the repository names no
    project or the project has no such file. Nothing the repository holds can refuse a launch,
    make it wait or select another project; a file that exists and cannot be read safely raises."""
    with ExitStack() as opened:
        try:
            fd = os.open(repo / "AGENTS.md", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            opened.callback(os.close, fd)
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return None
            with os.fdopen(fd, "rb", closefd=False) as entry:
                first = entry.readline(4097)
            if len(first) > 4096:
                return None
            first = first.decode("utf-8")
            match = re.match(r"<!-- Agent System entry for project ([\w.-]+)\.(?: |$)", first)
            if not match or match[1] in (".", ".."):
                return None
            path = private / "projects" / match[1] / name
            directory = os.open(private, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            opened.callback(os.close, directory)
            for part in ("projects", match[1]):
                directory = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                    dir_fd=directory)
                opened.callback(os.close, directory)
        except (OSError, ValueError):
            return None
        try:
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=directory)
            opened.callback(os.close, fd)
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("not a regular file")
            if info.st_nlink != 1:
                raise ValueError("link count is not 1")
            with os.fdopen(fd, encoding="utf-8", newline=newline, closefd=False) as file:
                return path, file.read()
        except FileNotFoundError:
            return None
        except (OSError, UnicodeError, ValueError) as error:
            raise ValueError(f"{path}: {error}") from error


def hidden_folders(repo, private, method, cache):
    """The folders this repository's project hides from sessions that build or review, from
    hidden-folders.txt in its private records: resolved, each once, of nested ones the outermost.
    A list that cannot be honoured raises, so that no session starts unprotected."""
    found = project_file(repo, private, "hidden-folders.txt", newline="")  # a carriage return is no line end
    if found is None:
        return []
    path, contents = found
    home = Path.home().resolve()
    apart = [repo, private, (cache / "am").resolve(), (cache / "am-pool").resolve()]
    folders = set()
    def literal(name):  # the permission rules of both agents carry the path as written
        if any(unicodedata.category(char) == "Cc" or char in "*?[]{}()\\" for char in name):
            raise ValueError("a control character or one of * ? [ ] { } ( ) \\ in the path")
    for number, line in enumerate(contents.split("\n"), 1):
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        try:
            if entry.startswith("~/"):
                entry = str(Path.home()) + entry[1:]
            if not entry.startswith("/"):
                raise ValueError("not an absolute path")
            literal(entry)
            literal(str(folder := Path(os.path.realpath(entry, strict=True))))
            if not folder.is_dir():
                raise ValueError("not a folder")
            if any(folder.is_relative_to(other) or other.is_relative_to(folder) for other in apart):
                raise ValueError("overlaps the repository, the private folder or the launcher's "
                                 "session and checkout folders")
            if any(other.is_relative_to(folder) for other in (home, method)):
                raise ValueError("holds the home folder or the method folder")
        except (OSError, ValueError) as error:
            raise ValueError(f"{path}: line {number}: {error}") from error
        folders.add(folder)
    return sorted(folder for folder in folders
                  if not any(folder != other and folder.is_relative_to(other) for other in folders))


def sign_in_folders(apart, covered):
    """The user's SSH, AWS and GitHub sign-ins, by resolved path, where they exist. Every role loses them."""
    found = []
    for name in (".ssh", ".aws", ".config/gh"):
        path = Path.home() / name
        try:
            folder = Path(os.path.realpath(path, strict=True))
        except OSError as error:
            if error.errno in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP):
                continue  # nothing there to read
            raise
        if any(other.is_relative_to(folder) for other in apart):
            raise ValueError(f"cannot hide {path}: it leads to {folder}, which holds a folder the session needs")
        if any(char in "*?[]{}()\\" or unicodedata.category(char) == "Cc" for char in str(folder)):
            raise ValueError(f"cannot hide {path}: a control character or one of * ? [ ] {{ }} ( ) \\ in its path")
        if not any(folder.is_relative_to(other) for other in (*covered, *found)):
            found.append(folder)
    return found


def sign_in_variable(name):
    return name.startswith("AWS_") or re.fullmatch(r"(GH|GITHUB)(_ENTERPRISE)?_TOKEN", name) is not None


def worker_notes(repo, private, private_forms, role, family):
    """Read this launch's notes without following links out of the project folder."""
    found = project_file(repo, private, "worker-notes.md")
    if found is None:
        return "", "none"
    path, contents = found
    if any(form in contents for form in private_forms):
        raise ValueError(f"{path}: contains the private folder path")
    words = len(contents.split())
    if words > 400:
        raise ValueError(f"{path}: {words} words exceeds the 400-word limit")
    sections, headings = [], []
    selected = False
    seen_heading = False
    for line in contents.splitlines(keepends=True):
        if line.startswith("## "):
            heading = line[3:].strip()
            readers = heading.lower().split()
            if not readers or any(word not in ("all", "builder", "verifier", "codex", "claude")
                                  for word in readers):
                raise ValueError(f"{path}: invalid section heading {heading!r}")
            seen_heading = True
            selected = all(word in ("all", role, family) for word in readers)
            if selected:
                headings.append(" ".join(heading.split()))
        elif not seen_heading and line.strip():
            raise ValueError(f"{path}: non-blank text before the first ## heading")
        if selected:
            sections.append(line)
    attached = "".join(sections)
    summary = (f"{path.name}; sections: {', '.join(headings)}; words: {len(attached.split())}"
               if headings else f"{path.name}; none applied; words: 0")
    return attached, summary


def review_leave_out(repo, private, head, snapshot):
    path = repo / "AGENTS.md"
    try:
        if not path.is_file():
            return []
        first = path.read_text(encoding="utf-8").split("\n", 1)[0]
        match = re.match(r"<!-- Agent System entry for project ([\w.-]+)\.(?: |$)", first)
        if not match or match[1] in (".", ".."):
            return []
        path = private / "projects" / match[1] / "review-leave-out.txt"
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []
    except (OSError, UnicodeError) as error:
        diagnostic(f"Warning: cannot read {path}: {error}; using a full checkout")
        return []
    entries = []
    for line in lines:
        if not line.strip() or line.startswith("#"):
            continue
        entry = os.path.normpath(line)
        if (line.startswith("/") or ".." in line.split("/") or entry == "." or "\0" in line
                or entry.split("/", 1)[0] in ("AGENTS.md", "CLAUDE.md", ".claude", ".codex")):
            diagnostic(f"Warning: ignoring invalid leave-out path {line!r}")
        elif entry not in entries:
            entries.append(entry)
    if not entries:
        return []
    # HEAD keeps deleted paths eligible for the full-checkout fallback.
    files = set()
    for revision in (snapshot, *([head] if head else [])):
        files.update(os.fsdecode(raw) for raw in git(
            repo, "--literal-pathspecs", "ls-tree", "--full-tree", "-r", "--name-only", "-z", revision,
            "--", *entries, text=False).split(b"\0") if raw)
    return [entry for entry in entries
            if any(name == entry or name.startswith(entry + "/") for name in files)]


def check_checkout(work, commit, pass_fds=()):
    run = partial(git, work, *CHECKOUT_CONFIG, pass_fds=pass_fds)
    # Status can report tracked files modified even immediately after a fresh
    # checkout (e.g. committed CRLF under eol=lf). Reused slots have their raw
    # content checked by checkout_mismatches; status judges only untracked files
    # and submodules.
    status = run("status", "--porcelain=v2", "-z", "--ignored=no", "--untracked-files=all",
                 "--ignore-submodules=none", text=False).split(b"\0")
    dirty = any(entry.startswith(b"? ") or (
        entry.startswith((b"1 ", b"2 ", b"u ")) and entry.split(b" ", 3)[2] != b"N...")
        for entry in status)
    if (run("rev-parse", "HEAD") != commit
            or run("rev-parse", "--abbrev-ref", "HEAD") != "HEAD" or dirty):
        raise ValueError("checkout is not clean and detached at the candidate")


def checkout_mismatches(work, pass_fds=(), paths=None, source=False):
    """Check raw content and (for slots) modes without writing the tree."""
    run = partial(git, work, *CHECKOUT_CONFIG, pass_fds=pass_fds)
    entries = []
    for entry in run("ls-files", "--stage", "-z", text=False).split(b"\0"):
        if entry:
            info, path = entry.split(b"\t", 1)
            if paths is not None and path not in paths:
                continue
            mode, blob, stage = info.split()
            if stage != b"0":
                raise ValueError("unmerged checkout index")
            entries.append((path, mode, blob))
    symlinks = run("config", "--type=bool", "--default=true", "--get", "core.symlinks") == "true"
    umask = os.umask(0)
    os.umask(umask)
    mismatches = []
    literal = {path for path, mode, _ in entries if mode == b"120000"}
    regular = []
    for path, mode, blob in entries:
        file = work / os.fsdecode(path)
        try:
            info = file.lstat()
            actual = info.st_mode
        except (FileNotFoundError, NotADirectoryError):
            mismatches.append(path)
            continue
        if stat.S_ISREG(actual) and not os.access(file, os.R_OK):
            raise PermissionError(f"unreadable checkout file: {file}")
        if mode == b"160000":  # Never let status traverse a substituted gitlink.
            if not stat.S_ISDIR(actual):
                mismatches.append(path)
            continue
        if not source and info.st_nlink > 1:
            mismatches.append(path)
        elif mode == b"120000" and symlinks:
            if not stat.S_ISLNK(actual) or run("hash-object", "--stdin",
                    input=os.fsencode(os.readlink(file)), text=False) != blob:
                mismatches.append(path)
        elif (not stat.S_ISREG(actual)
              or (not source and stat.S_IMODE(actual) != (
                  (0o777 if mode == b"100755" else 0o666) & ~umask))):
            mismatches.append(path)
        else:
            regular.append((path, blob))
    if not regular:
        return mismatches
    # --stdin-paths accepts Git's C-quoted filenames, including embedded newlines.
    quoted = b"".join(b'"' + b"".join(
        bytes([byte]) if 32 <= byte < 127 and byte not in (34, 92)
        else f"\\{byte:03o}".encode() for byte in path) + b'"\n' for path, _ in regular)
    hashes = run("hash-object", "--no-filters", "--stdin-paths",
                 input=quoted, text=False).splitlines()
    if len(hashes) != len(regular):
        raise ValueError("incomplete checkout content check")
    # Raw bytes equal to a blob can still need checkout conversion after
    # attributes change. LF output is an identity conversion; CRLF, ident,
    # encodings and filters may change even those otherwise matching blobs.
    paths = b"\0".join(path for path, _ in regular) + b"\0"
    attrs = run("check-attr", "--all", "-z", "--stdin", input=paths, text=False).split(b"\0")
    attributes = {}
    for i in range(0, len(attrs) - 2, 3):
        attributes.setdefault(attrs[i], {})[attrs[i + 1]] = attrs[i + 2]
    autocrlf = run("config", "--type=bool-or-str", "--default=false", "--get", "core.autocrlf")
    eol = run("config", "--default=native", "--get", "core.eol").lower()
    for (path, blob), raw in zip(regular, hashes):
        if path in literal:  # core.symlinks=false checks out the literal link target.
            if raw != blob:
                mismatches.append(path)
            continue
        attr = attributes.get(path, {})
        converts = any(attr.get(name, b"unset") not in (b"unset", b"unspecified")
                       for name in (b"ident", b"filter", b"working-tree-encoding", b"crlf"))
        converts |= (attr.get(b"text") != b"unset" and attr.get(b"eol") != b"lf"
                     and (attr.get(b"eol") == b"crlf" or autocrlf == "true"
                          or (autocrlf != "input" and eol == "crlf"
                              and attr.get(b"text", b"unset") != b"unset")))
        if raw == blob and not converts:
            continue
        # Use a single-object response: batch --filters reports the ORIGINAL
        # blob size, so arbitrary converted binary output cannot be framed by it.
        content = subprocess.check_output([
            "git", "--no-optional-locks", "-C", str(work), *GIT_CONFIG, *CHECKOUT_CONFIG,
            "cat-file", "--filters", "--path=" + os.fsdecode(path), blob.decode()], pass_fds=pass_fds)
        digest = hashlib.new("sha1" if len(blob) == 40 else "sha256")
        digest.update(b"blob " + str(len(content)).encode() + b"\0")
        digest.update(content)
        if digest.hexdigest().encode() != raw:
            mismatches.append(path)
    return mismatches


def remove_checkout_tree(path):
    def writable_retry(function, name, error):
        if not isinstance(error, PermissionError):
            raise error
        # Removing a file needs write permission on its parent; descending into
        # a directory needs search permission on the directory itself as well.
        parent = Path(name).parent
        parent.chmod(parent.stat().st_mode | 0o700)
        if function in (os.open, os.scandir):
            if stat.S_ISDIR(Path(name).lstat().st_mode):
                os.chmod(name, os.stat(name).st_mode | 0o700)
            remove_checkout_tree(Path(name))
        else:
            function(name)
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, onexc=writable_retry)
    else:
        try:
            path.unlink(missing_ok=True)
        except PermissionError as error:
            writable_retry(os.unlink, path, error)


class SessionFolder(tempfile.TemporaryDirectory):
    """A temporary folder whose removal changes the mode of its own folders only.

    The standard removal also resets a file it cannot delete, which reaches any
    file outside the session that an agent hard-linked into it."""

    @classmethod
    def _rmtree(cls, name, **_):
        try:
            try:
                shutil.rmtree(name)
            except PermissionError:
                cls.unlock(name)
                for _, folders, _, parent in os.fwalk(name, follow_symlinks=False):
                    for folder in folders:
                        cls.unlock(folder, parent)
                shutil.rmtree(name)
        except FileNotFoundError:
            pass

    @staticmethod
    def unlock(name, parent=None):
        # Pin the folder itself, never a link's target. Opening it needs no permission on it.
        # A failure shows up when the removal is repeated.
        try:
            descriptor = os.open(name, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        except OSError:
            return
        try:
            os.chmod(f"/proc/self/fd/{descriptor}", stat.S_IMODE(os.fstat(descriptor).st_mode) | 0o700)
        except OSError:
            pass
        finally:
            os.close(descriptor)


def remove_unused_storage(cache):
    """Best effort: remove the launcher's own expired slots and session folders.

    Every removal goes through descriptors of folders checked and locked first,
    so renaming or replacing a path meanwhile cannot redirect it."""
    now = time.time()
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW

    def mine(descriptor):
        info = os.fstat(descriptor)
        return stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()

    def exclusive(descriptor):
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    def kind(name, descriptor):
        try:
            return stat.S_IFMT(os.stat(name, dir_fd=descriptor, follow_symlinks=False).st_mode)
        except FileNotFoundError:
            return None

    def writable(descriptor):
        # Build output can be read-only; open each folder without following links, then fchmod.
        os.fchmod(descriptor, stat.S_IMODE(os.fstat(descriptor).st_mode) | 0o700)
        for entry in os.scandir(descriptor):
            if entry.is_dir(follow_symlinks=False):
                # A folder without read permission cannot be pinned first: it stays, reported.
                child = os.open(entry.name, flags, dir_fd=descriptor)
                try:
                    writable(child)
                finally:
                    os.close(child)

    def clear(descriptor, keep):
        for attempt in (1, 2):
            try:
                for entry in os.scandir(descriptor):
                    if entry.name in keep:
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        shutil.rmtree(entry.name, dir_fd=descriptor)
                    else:
                        os.unlink(entry.name, dir_fd=descriptor)
                return
            except PermissionError:
                if attempt == 2:
                    raise
                writable(descriptor)

    def still(name, parent, descriptor):
        return os.path.samestat(os.stat(name, dir_fd=parent, follow_symlinks=False), os.fstat(descriptor))

    try:
        pools = os.open(cache / "am-pool", flags)
    except OSError:
        pools = None
    if pools is not None:
        try:
            names = sorted(name for name in os.listdir(pools) if re.fullmatch(r".+-[0-9a-f]{12}", name))
        except OSError:
            names = []
        for name in names:
            opened = []
            try:
                pool = os.open(name, flags, dir_fd=pools)
                opened.append(pool)
                # Ranking holds this shared; hold it only while choosing slots.
                if not mine(pool) or not exclusive(pool):
                    continue
                chosen = []
                for number in range(1, POOL_SLOTS + 1):
                    slot, metadata = f"slot-{number}", f"slot-{number}.json"
                    try:
                        # Leasing removes the metadata during a reset; a launcher that died
                        # there leaves a checkout without it, aged by the folder itself.
                        if kind(metadata, pool) is None and kind(slot, pool) == stat.S_IFDIR:
                            info = os.stat(slot, dir_fd=pool, follow_symlinks=False)
                        else:
                            info = os.stat(metadata, dir_fd=pool, follow_symlinks=False)
                            if not stat.S_ISREG(info.st_mode):
                                continue
                            checkout_metadata(cache / "am-pool" / name / metadata)
                        if now - info.st_mtime <= POOL_RETENTION_DAYS * 86400:
                            continue
                        lock = os.open(slot + ".lock", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=pool)
                        opened.append(lock)
                        if not stat.S_ISREG(os.fstat(lock).st_mode) or not exclusive(lock):
                            continue
                        checkout = None
                        if kind(slot, pool) is not None:
                            checkout = os.open(slot, flags, dir_fd=pool)
                            opened.append(checkout)
                            # A launcher checkout is a linked worktree (.git is a file); an empty
                            # folder is what an interrupted removal leaves before its rmdir.
                            if not mine(checkout) or (os.listdir(checkout)
                                                      and kind(".git", checkout) != stat.S_IFREG):
                                continue
                        chosen.append((slot, metadata, info, checkout))
                    except FileNotFoundError:
                        pass
                    except Exception as error:
                        diagnostic(f"Storage cleanup skipped {cache / 'am-pool' / name / slot}: {error}")
                fcntl.flock(pool, fcntl.LOCK_UN)
                for slot, metadata, info, checkout in chosen:
                    try:
                        if os.stat(metadata if kind(metadata, pool) else slot, dir_fd=pool,
                                   follow_symlinks=False).st_mtime != info.st_mtime:
                            continue
                        if checkout is not None:
                            # .git goes last, so an interrupted removal still looks like a checkout.
                            clear(checkout, {".git"})
                            if kind(".git", checkout) is not None:
                                os.unlink(".git", dir_fd=checkout)
                            if still(slot, pool, checkout):
                                os.rmdir(slot, dir_fd=pool)
                        # The launcher writes only a file there; leave anything else alone.
                        if kind(metadata + ".tmp", pool) == stat.S_IFREG:
                            os.unlink(metadata + ".tmp", dir_fd=pool)
                        # Metadata last: an interrupted removal is retried by a later launch.
                        if kind(metadata, pool) is not None:
                            os.unlink(metadata, dir_fd=pool)
                    except FileNotFoundError:
                        pass
                    except Exception as error:
                        diagnostic(f"Storage cleanup skipped {cache / 'am-pool' / name / slot}: {error}")
            except FileNotFoundError:
                pass
            except Exception as error:
                diagnostic(f"Storage cleanup skipped {cache / 'am-pool' / name}: {error}")
            finally:
                for descriptor in opened:
                    os.close(descriptor)
        os.close(pools)

    try:
        root = os.open(cache / "am", flags)
    except FileNotFoundError:
        return
    except OSError as error:
        diagnostic(f"Storage cleanup skipped session folders: {error}")
        return
    try:
        if not mine(root):
            return
        resolved = Path(os.path.realpath(cache / "am"))
        # A session's scope exists in the cgroup tree while any of its processes run.
        try:
            scopes = {entry.name for entry in os.scandir(agents_slice())}
        except FileNotFoundError:
            scopes = set()
        for name in sorted(os.listdir(root)):
            # tempfile's names; the launcher's mode and marker, or an older launcher's
            # answer file, tell its folders from ones agents made by hand. A removal in
            # progress renames the folder in the root, which agents do not write.
            started = name.startswith(".removing-")
            if not re.fullmatch(r"[a-z0-9_]{8}", name.removeprefix(".removing-")):
                continue
            folder = None
            try:
                folder = os.open(name, flags, dir_fd=root)
                info = os.fstat(folder)
                if not mine(folder) or stat.S_IMODE(info.st_mode) != 0o700:
                    continue
                if not started and not (kind("tmp", folder) == stat.S_IFDIR and (
                        kind(".am-session", folder) == stat.S_IFREG or kind("answer", folder) == stat.S_IFREG)):
                    continue
                if any(unit.endswith(f"-{name.removeprefix('.removing-')}.scope") for unit in scopes):
                    continue
                # Lock before judging age: a launcher holds it shared while it runs.
                if not exclusive(folder) or not still(name, root, folder):
                    continue
                if not started:
                    def unreadable(error):
                        raise error  # Unseen contents may be recent: keep the folder, say why.
                    latest = os.fstat(folder).st_mtime  # Read under the lock.
                    for _, directories, files, parent in os.fwalk(".", dir_fd=folder, follow_symlinks=False,
                                                                onerror=unreadable):
                        for item in directories + files:
                            latest = max(latest, os.stat(item, dir_fd=parent, follow_symlinks=False).st_mtime)
                    if now - latest <= SESSION_RETENTION_DAYS * 86400:
                        continue
                users = session_users()  # Per candidate: a process may enter it meanwhile.
                if users is None or any(Path(path).is_relative_to(resolved / name) for path in users):
                    continue
                if not started:
                    target = ".removing-" + name
                    if kind(target, root) is not None:
                        continue
                    os.rename(name, target, src_dir_fd=root, dst_dir_fd=root)
                    name = target
                clear(folder, ())
                if still(name, root, folder):
                    os.rmdir(name, dir_fd=root)
            except FileNotFoundError:
                pass
            except OSError as error:
                if error.errno != errno.ELOOP and error.errno != errno.ENOTDIR:
                    diagnostic(f"Storage cleanup skipped {cache / 'am' / name}: {error}")
            except Exception as error:
                diagnostic(f"Storage cleanup skipped {cache / 'am' / name}: {error}")
            finally:
                if folder is not None:
                    os.close(folder)
    finally:
        os.close(root)


def session_users():
    """Working folders and TMPDIRs of this user's processes, or None if unreadable."""
    paths = []
    for process in Path("/proc").iterdir():
        if not process.name.isdigit():
            continue
        try:
            if process.stat().st_uid != os.getuid():
                continue
            working = os.readlink(process / "cwd")
            paths.append(os.path.realpath(working))
            for item in (process / "environ").read_bytes().split(b"\0"):
                if item.startswith((b"TMPDIR=", b"TMP=", b"TEMP=")):
                    paths.append(os.path.realpath(os.path.join(working, os.fsdecode(item.split(b"=", 1)[1]))))
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            # Gone, or not dumpable (setuid helpers, keyrings): no launcher session runs so.
            continue
        except OSError as error:
            diagnostic(f"Storage cleanup skipped session folders: cannot read {process}: {error}")
            return None
    return paths


def check_checkout_parents(work, paths, missing_ok=False, directory_mode=None):
    if directory_mode is not None:
        work.chmod(directory_mode)
    checked = {work}
    for raw in paths:
        relative = Path(os.fsdecode(raw))
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("checkout path escapes checkout")
        parent = work
        for part in relative.parts[:-1]:
            parent /= part
            if parent in checked:
                continue
            try:
                mode = parent.lstat().st_mode
            except FileNotFoundError:
                if missing_ok:
                    break
                raise
            if not stat.S_ISDIR(mode):
                raise ValueError("checkout path has a non-directory parent")
            if directory_mode is not None and stat.S_IMODE(mode) != directory_mode:
                parent.chmod(directory_mode)
            checked.add(parent)


def clean_checkout_rules(work, paths, directory_mode, pass_fds):
    run = partial(git, work, *CHECKOUT_CONFIG, pass_fds=pass_fds)
    # Ignore rules left by an agent must not shield other untracked files.
    # Rule files within an already ignored directory affect only ignored paths
    # and belong to the warm build tree. Check parents without a trailing slash:
    # a directory's own .gitignore must not make that directory look ignored.
    leftovers = [raw for raw in run("ls-files", "--others", "-z", "--",
                 ".gitattributes", ":(glob)**/.gitattributes", ".gitignore", ":(glob)**/.gitignore",
                 text=False).split(b"\0") if raw]
    # A directory containing tracked files is not wholly ignored: its rules
    # can still alter the committed checkout's bytes.
    ignored_dirs = set()
    checked_dirs = {parent for raw in paths for parent in Path(os.fsdecode(raw)).parents}
    for raw in sorted(leftovers, key=lambda path: len(Path(os.fsdecode(path)).parts)):
        relative = Path(os.fsdecode(raw))
        for parent in reversed(relative.parents):
            if parent in ignored_dirs:
                break
            if parent == Path(".") or parent in checked_dirs:
                continue
            try:
                run("check-ignore", "-q", "--", str(parent))
            except subprocess.CalledProcessError as error:
                if error.returncode != 1:
                    raise
                checked_dirs.add(parent)
            else:
                ignored_dirs.add(parent)
                break
        else:
            check_checkout_parents(work, [raw], directory_mode=directory_mode)
            (work / os.fsdecode(raw)).unlink()


def reset_checkout(work, common, commit, deep_clean, pass_fds=()):
    run = partial(git, work, *CHECKOUT_CONFIG, pass_fds=pass_fds)
    admin = Path(run("rev-parse", "--absolute-git-dir"))
    # Check both directions before touching any Git state. A slot's .git can
    # have been replaced with a pointer to the user's main Git directory.
    if (admin.parent != common / "worktrees" or admin.is_symlink()
            or admin.resolve() != admin
            or registered_gitfile(admin) != work / ".git"):
        raise ValueError("checkout Git directory is not its own worktree registration")
    # Everything else is private state from a previous session: operation
    # state, config, attributes, refs, reflogs and locks. Keep the index's stat
    # data so unchanged files need not be rehashed by checkout.
    for path in admin.iterdir():
        if path.name in ("HEAD", "commondir", "gitdir", "locked"):
            continue
        if path.name == "index" and path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1:
            continue
        if path.is_dir() and not path.is_symlink():
            remove_checkout_tree(path)
        else:
            path.unlink()
    (admin / "refs").mkdir()
    # Restore the OLD committed tree in the index first, including staged
    # deletions of paths that the new candidate ignores. Preserve stat data
    # for unchanged entries, but discard all assume-unchanged/skip-worktree bits.
    flagged = [entry[2:] for entry in run("ls-files", "-v", "-z", text=False).split(b"\0")
               if entry and (entry[:1] == b"S" or entry[:1].islower())]
    if flagged:
        for flag in ("--no-skip-worktree", "--no-assume-unchanged"):
            run("update-index", flag, "-z", "--stdin", input=b"\0".join(flagged) + b"\0", text=False)
    run("-c", "core.ignorestat=false", "read-tree", "--reset", "HEAD")
    umask = os.umask(0)
    os.umask(umask)
    directory_mode = 0o777 & ~umask
    # Git does not restore directory modes. Restore old tracked parents before
    # unlink/checkout, rejecting symlinks before Git can write through them.
    # Then restore the new tree's parents after checkout creates them.
    paths = [raw for raw in run("ls-files", "-z", text=False).split(b"\0") if raw]
    check_checkout_parents(work, paths, missing_ok=True, directory_mode=directory_mode)
    clean_checkout_rules(work, paths, directory_mode, pass_fds)
    run("-c", "core.ignorestat=false", "checkout", "-q", "--force", "--detach", commit)
    paths = [raw for raw in run("ls-files", "-z", text=False).split(b"\0") if raw]
    check_checkout_parents(work, paths, directory_mode=directory_mode)
    # Recheck against the candidate: old or locally edited ignore rules may
    # have shielded a directory that the candidate no longer ignores.
    clean_checkout_rules(work, paths, directory_mode, pass_fds)
    # Fresh worktrees have empty gitlink directories. Empty populated modules
    # directly: submodule deinit would change the shared repository config.
    gitlinks = [entry.split(b"\t", 1)[1] for entry in
                run("ls-files", "--stage", "-z", text=False).split(b"\0")
                if entry.startswith(b"160000 ")]
    check_checkout_parents(work, gitlinks, missing_ok=True)
    for raw in gitlinks:
        path = work / os.fsdecode(raw)
        remove_checkout_tree(path)
        path.mkdir(parents=True)
    mismatches = checkout_mismatches(work, pass_fds)
    if mismatches:
        check_checkout_parents(work, mismatches)
        for raw in mismatches:
            path = work / os.fsdecode(raw)
            remove_checkout_tree(path)
        run("checkout-index", "--index", "--force", "-z", "--stdin",
            input=b"\0".join(mismatches) + b"\0", text=False)
        if checkout_mismatches(work, pass_fds):
            raise ValueError("checkout bytes or modes differ from candidate")
    # Keep internal dependency links, including dangling ones. An external link
    # invalidates its whole ignored tree, so tools cannot mistake it for an
    # installed dependency tree. Never let a FIFO/socket survive as input.
    ignored = {Path(os.fsdecode(raw.rstrip(b"/"))) for raw in run(
        "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z",
        text=False).split(b"\0") if raw}
    ignored_parents = {parent for path in ignored for parent in (path, *path.parents)}
    tracked = set(paths)
    pending = [(work, None)]
    unsafe = set()
    while pending:
        directory, ignored_root = pending.pop()
        # scandir reuses directory-entry type information without statting each
        # build file. Errors must propagate so an unreadable tree is recreated.
        with os.scandir(directory) as entries:
            for entry in entries:
                path = Path(entry.path)
                if path == work / ".git":
                    continue
                relative = path.relative_to(work)
                root = ignored_root or (path if relative in ignored else None)
                if entry.is_dir(follow_symlinks=False):
                    pending.append((path, root))
                elif os.fsencode(relative) not in tracked:
                    if entry.is_symlink() and (root or relative in ignored_parents):
                        try:
                            internal = path.resolve().is_relative_to(work)
                        except (OSError, RuntimeError):
                            internal = False
                        if not internal:
                            unsafe.add(root or path)
                    elif not entry.is_symlink() and not entry.is_file(follow_symlinks=False):
                        path.unlink()
    for path in unsafe:
        remove_checkout_tree(path)
    run("-c", "core.excludesFile=", "clean", "-ffd" + ("x" if deep_clean else ""))
    check_checkout(work, commit, pass_fds)


def nonregular_metadata_paths(metadata, temporary):
    return [path for path in (metadata, temporary)
            if os.path.lexists(path) and not stat.S_ISREG(path.lstat().st_mode)]


def checkout_metadata(metadata):
    # Ranking reads without a lease. Never follow a symlink or wait on a FIFO,
    # including if the path changes between inspection and opening it.
    with os.fdopen(os.open(metadata, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)) as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ValueError("non-regular metadata path")
        previous = json.load(source)
    if (type(previous["uses"]) is not int or not 0 <= previous["uses"] <= POOL_USES
            or not re.fullmatch(r"[0-9a-f]{40,64}", previous["commit"])
            or not isinstance(previous["commits"], list)
            or not 1 <= len(previous["commits"]) <= previous["uses"]
            or previous["commits"][-1] != previous["commit"]
            or any(not re.fullmatch(r"[0-9a-f]{40,64}", item) for item in previous["commits"])):
        raise ValueError("invalid metadata")
    return previous


def checkout_changes(repo, previous, commit, force_clean, untracked=None):
    reasons = []
    if force_clean:
        reasons.append("--clean-checkout")
    if previous["uses"] >= POOL_USES:
        reasons.append(f"{POOL_USES} uses")
    distance = float("inf")
    if previous["commit"]:
        try:
            changes = [] if previous["commit"] == commit else git(
                repo, "diff", "--no-renames", "--name-status", "-z",
                previous["commit"], commit, text=False).split(b"\0")[:-1]
            changed = changes[1::2]
            distance = len(changed)
            if any(Path(os.fsdecode(path)).name in BUILD_INPUTS
                   or Path(os.fsdecode(path)).name.startswith(("rust-toolchain", "requirements"))
                   for path in changed):
                reasons.append("lockfile or toolchain changed")
            if any(Path(os.fsdecode(path)).name == "Cargo.toml" for path in changed):
                reasons.append("Cargo manifest changed")
            if any(Path(os.fsdecode(path)).name == "main.rs"
                   or "/src/bin/" in "/" + os.fsdecode(path)
                   for status, path in zip(changes[::2], changed) if status == b"D"):
                reasons.append("Cargo executable source removed")
            # Ranking is only a preference. History and untracked-file checks
            # belong to the authoritative decision after acquiring the lease.
            if untracked is not None:
                if previous["commits"] and git(
                        repo, "cat-file", "--batch-check=%(objecttype)", "-z",
                        input=b"\0".join(os.fsencode(revision) for revision in previous["commits"]) + b"\0",
                        text=False) != b"\n".join(b"commit" for _ in previous["commits"]):
                    reasons.append("missing previous commit")
                objects = [os.fsencode(revision + ":" + path)
                           for revision in previous["commits"] for path in untracked]
                # Compare the entire all-missing response: missing paths can
                # contain newlines that look like successful object responses.
                if objects and git(repo, "cat-file", "--batch-check=%(objectname)", "-z",
                        input=b"\0".join(objects) + b"\0", text=False) != b"\n".join(
                            item + b" missing" for item in objects):
                    reasons.append("untracked source file was previously tracked")
        except (ValueError, subprocess.CalledProcessError):
            reasons.append("missing previous commit")
    return "; ".join(reasons), distance


def lease_checkout(*args, **kwargs):
    # Ranking reads slots before locking them; storage cleanup skips a pool while
    # any launcher holds this shared lock on the pool folder.
    ranking = []
    try:
        return choose_checkout(*args, ranking=ranking, **kwargs)
    finally:
        for descriptor in ranking:
            os.close(descriptor)


def choose_checkout(repo, cache, commit, fresh, leases, force_clean, untracked=(), before_commit="",
                    reserved=None, ranking=None):
    # Reftable keeps per-worktree refs in admin/reftable, which the pool's
    # admin-state reset cannot discard. Bypass it before creating any slots.
    if git(repo, "config", "--default=files", "--get", "extensions.refStorage") == "reftable":
        git(repo, *CHECKOUT_CONFIG, "worktree", "add", "--detach", str(fresh), commit)
        check_checkout(fresh, commit)
        return fresh, "reftable; fresh session worktree", None
    common = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    main = os.fsdecode(git(repo, "worktree", "list", "--porcelain", "-z",
                           text=False).split(b"\0", 1)[0]).removeprefix("worktree ")
    key = hashlib.sha256(os.fsencode(common)).hexdigest()[:12]
    pool = (cache / "am-pool" / f"{Path(main).name}-{key}").resolve()
    pool.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(pool, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    ranking.append(descriptor)
    fcntl.flock(descriptor, fcntl.LOCK_SH)
    failures = []
    reservation = None
    excluded = set()

    def candidates():
        nonlocal reservation
        if reserved is not None:
            number, paths, lock = reserved
            yield number, paths, lock
            excluded.add(number)
        ranked = []
        before_ranked = []
        for number in range(1, POOL_SLOTS + 1):
            if number in excluded:
                continue
            slot = pool / f"slot-{number}"
            metadata = slot.with_suffix(".json")
            temporary = metadata.with_suffix(".json.tmp")
            paths = (slot, metadata, temporary)
            if not any(os.path.lexists(path) for path in paths):
                rank, distance = 1, 0
            else:
                try:
                    if nonregular_metadata_paths(metadata, temporary):
                        raise ValueError("non-regular metadata path")
                    previous = checkout_metadata(metadata)
                    reason, distance = checkout_changes(repo, previous, commit, force_clean)
                    rank = 2 if reason else 0
                    if before_commit:
                        before_reason, before_distance = checkout_changes(repo, previous, before_commit, force_clean)
                        before_ranked.append((2 if before_reason else 0, before_distance, number))
                except (OSError, ValueError, KeyError, TypeError):
                    rank, distance = 3, 0
            if before_commit and rank in (1, 3):
                before_ranked.append((rank, 0, number))
            if rank == 0 and distance == 0 and not before_commit:
                # No later slot can improve this preference. Resume ranking
                # only if this exact match is busy or unusable.
                yield number, paths, None
            else:
                ranked.append((rank, distance, number, paths))
        # Minimise the combined rank, then the total distance. Equal totals
        # retain the ordinary candidate-first ranking. Lease both slots without
        # waiting, so the before preference survives the candidate's reset.
        pairs = sorted((
            (rank + before_rank, distance + before_distance,
             (rank, distance, number), (before_rank, before_distance, before_number), paths)
            for rank, distance, number, paths in ranked
            for before_rank, before_distance, before_number in before_ranked
            if number != before_number))
        for _, _, (_, _, number), (_, _, before_number), paths in pairs:
            if number in excluded or before_number in excluded:
                continue
            lock = try_lock(number)
            if lock is None:
                continue
            before_lock = try_lock(before_number)
            if before_lock is None:
                lock.close()
                continue
            before_slot = pool / f"slot-{before_number}"
            before_metadata = before_slot.with_suffix(".json")
            reservation = (before_number, (before_slot, before_metadata,
                                           before_metadata.with_suffix(".json.tmp")), before_lock)
            leases.append(before_lock)
            yield number, paths, lock
            # A failed candidate reset must release its paired before slot
            # before trying another assignment. Success keeps the reservation.
            leases.remove(before_lock)
            before_lock.close()
            reservation = None
            excluded.add(number)
        for _, _, number, paths in sorted(ranked):
            if number not in excluded:
                yield number, paths, None

    def try_lock(number):
        slot = pool / f"slot-{number}"
        lockpath = pool / f"slot-{number}.lock"
        lock = None
        try:
            # Never follow a lock symlink or block while opening a FIFO. Do
            # not replace malformed lock inodes: another launcher may already
            # have one open, and replacement would split the exclusive lease.
            if os.path.lexists(lockpath) and not stat.S_ISREG(lockpath.lstat().st_mode):
                raise ValueError("non-regular lock path")
            lock = os.fdopen(os.open(lockpath, os.O_CREAT | os.O_RDWR | os.O_APPEND
                                    | os.O_NOFOLLOW | os.O_NONBLOCK, 0o666), "a+b")
            if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
                raise ValueError("non-regular lock path")
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if not os.path.samestat(os.fstat(lock.fileno()), lockpath.lstat()):
                raise ValueError("lock path changed while acquiring lease")
        except BlockingIOError:
            if lock is not None:
                lock.close()
            return None
        except (OSError, ValueError) as error:
            if lock is not None:
                lock.close()
            excluded.add(number)
            failure = f"pool slot {slot} unusable: {error}"
            diagnostic(failure)
            failures.append(failure)
            return None
        return lock

    # This is only a preference: metadata or availability may change before the
    # non-blocking lease succeeds. Recompute cleaning under that lease.
    for number, (slot, metadata, temporary), lock in candidates():
        lock = lock if lock is not None else try_lock(number)
        if lock is None:
            continue
        if lock not in leases:
            leases.append(lock)
        pass_fds = tuple(lease.fileno() for lease in leases)
        leased_git = partial(git, pass_fds=pass_fds)
        new_slot = not any(os.path.lexists(path) for path in (slot, metadata, temporary))
        reasons = ["new slot"] if new_slot else []
        try:
            nonregular = nonregular_metadata_paths(metadata, temporary)
            for path in nonregular:
                remove_checkout_tree(path)
            if nonregular:
                reasons.append("non-regular metadata path")
            previous = checkout_metadata(metadata)
        except (OSError, ValueError, KeyError, TypeError):
            previous = {"uses": 0, "commit": "", "commits": []}
            if not new_slot:
                reasons.append("missing or corrupt metadata")
                # The history is unusable, so cleaning is already mandatory.
                # Still report changes from the checkout's actual commit.
                try:
                    previous["commit"] = leased_git(slot, "rev-parse", "--verify", "HEAD^{commit}")
                except (OSError, subprocess.CalledProcessError):
                    pass
        changed_reason, _ = checkout_changes(repo, previous, commit, force_clean, untracked)
        reason = "; ".join(filter(None, [changed_reason, *reasons]))
        # Absence is an interrupted-reset marker.
        metadata.unlink(missing_ok=True)
        try:
            registered = leased_git(repo, "worktree", "list", "--porcelain", "-z", text=False)
            if (b"worktree " + os.fsencode(slot.resolve()) + b"\0" not in registered
                    or slot.is_symlink() or not slot.is_dir()
                    or Path(leased_git(slot, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve() != common):
                raise ValueError("missing checkout or registration")
            if previous["commit"] != leased_git(slot, "rev-parse", "HEAD"):
                reason = (reason + "; " if reason else "") + "checkout differs from metadata"
            reset_checkout(slot, common, commit, bool(reason), pass_fds)
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            if not new_slot or str(error) != "missing checkout or registration":
                reason = (reason + "; " if reason else "") + f"recreated ({error})"
            try:
                cleanup_worktrees(repo, slot, pass_fds)
                remove_checkout_tree(slot)
                cleanup_worktrees(repo, slot, pass_fds)
                git(repo, *CHECKOUT_CONFIG, "-c", "worktree.useRelativePaths=false",
                    "worktree", "add", "--detach", str(slot), commit, pass_fds=pass_fds)
                reset_checkout(slot, common, commit, True, pass_fds)
            except (OSError, ValueError, subprocess.CalledProcessError) as error:
                failure = f"pool slot {slot} unusable: {error}"
                diagnostic(failure)
                failures.append(failure)
                cleanup_worktrees(repo, slot, pass_fds)
                leases.remove(lock)
                lock.close()
                continue
        # A leftover here can be another name of a file elsewhere: start a new file, never write into it.
        temporary.unlink(missing_ok=True)
        with temporary.open("x") as target:
            json.dump({"uses": 1 if reason else previous["uses"] + 1, "commit": commit,
                       "commits": [commit] if reason else previous["commits"] + [commit]}, target)
        temporary.replace(metadata)
        return slot, "; ".join([*failures, f"pool {slot}",
                               f"deep clean: {reason}" if reason else "warm reset"]), reservation
    git(repo, *CHECKOUT_CONFIG, "worktree", "add", "--detach", str(fresh), commit)
    check_checkout(fresh, commit)
    return fresh, "; ".join([*failures, "pool busy or slots unusable; fresh session worktree"]), None


def main():
    global CLEANUP_FAILURES
    if any(arg == "--wait" or arg.startswith("--wait=") for arg in sys.argv[1:]):
        return wait_sessions()
    if sys.argv[1:] == ["--wait-for-room"]:
        diagnostic(wait_for_room())
        return 0
    if sys.argv[1:2] == ["--open"]:
        return open_tasks()
    if sys.argv[1:2] == ["--log"]:
        return log_line()
    parser = argparse.ArgumentParser(description=__doc__,
                                     epilog="Use --wait OUT [OUT ...] [--any] [--deadline-sec N] to wait for launcher sessions. "
                                     "Use --wait-for-room alone to wait for memory and IO room for a build gate. "
                                     "Use --open FOLDER to list a project's open tasks, oldest first. "
                                     "Use --log FILE TEXT to add a line with the current time to a record.")
    parser.add_argument("--role", required=True, choices=("builder", "investigator", "verifier", "challenger", "reviewer"))
    parser.add_argument("--family", required=True, choices=("claude", "codex"))
    parser.add_argument("--brief", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--repo", default=Path.cwd(), type=Path)
    parser.add_argument("--author-family", choices=("claude", "codex"))
    parser.add_argument("--same-family-reason")
    parser.add_argument("--private", default=DEFAULT_PRIVATE)
    parser.add_argument("--full-checkout", action="store_true",
                        help="include all paths even when a review leave-out list is configured")
    parser.add_argument("--before", help="required for verifiers: baseline commit, or none for no before checkout")
    parser.add_argument("--clean-checkout", action="store_true",
                        help="deep-clean verifier checkouts, including ignored build output")
    parser.add_argument("--timeout", type=float)
    parser.add_argument("--writable", action="append", default=[], type=Path, metavar="DIR")
    parser.add_argument("--network", action="store_true")
    parser.add_argument("--web", action="store_true",
                        help="enable web research for a read-only, private-folder-shielded investigator (Claude only)")
    local = Path(__file__).resolve().parent
    parser.add_argument("--method", default=local if (local / "roles").is_dir()
                        else Path("~/.local/share/agent-method"), type=Path)
    # Even argument errors belong in the result when --out identifies a destination.
    def argument_error(message):
        raise argparse.ArgumentError(None, message)
    original_error = parser.error
    parser.error = argument_error
    args = argparse.Namespace()
    parse_error = None
    try:
        parser.parse_args(namespace=args)
    except argparse.ArgumentError as error:
        destination_parser = argparse.ArgumentParser(add_help=False)
        destination_parser.add_argument("--out", type=Path)
        destination, _ = destination_parser.parse_known_args()
        if destination.out is None:
            original_error(str(error))
        args.out = destination.out
        parse_error = str(error)
    try:
        result = ResultDestination(args)
    except Exception as error:
        diagnostic(f"Cannot prepare result destination {args.out}: {error}")
        return 2
    def handle_signal(signum, frame):
        if result.signal_code is not None:
            return
        result.signal_code = 128 + signum
        if (result.claimed and not result.finalizing and not result.spawning
                and result.saved is None):
            interrupted(signum, frame)
    previous_handlers = {}
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        previous_handlers[sig] = signal.getsignal(sig)
        if sig != signal.SIGHUP or previous_handlers[sig] != signal.SIG_IGN:
            signal.signal(sig, handle_signal)
    parser.error = argument_error
    CLEANUP_FAILURES = None
    try:
        result.claim(args)
        if result.signal_code is not None:
            raise KeyboardInterrupt(result.signal_code - 128)
        if parse_error is not None:
            code = result.refused(parse_error)
        else:
            code = launch(parser, args, result)
    except Exception as error:
        result.finalizing = True
        if result.saved is not None:
            if CLEANUP_FAILURES is None:
                CLEANUP_FAILURES = []
            cleanup_failed("launcher", error)
            code = result.code or 3
        elif not result.claimed:
            diagnostic(f"Cannot prepare result destination {args.out}: {error}")
            code = 2
        else:
            code = result.refused(str(error) or type(error).__name__)
    except KeyboardInterrupt as error:
        result.finalizing = True
        code = 128 + (error.args[0] if error.args else signal.SIGINT)
        if result.saved is None and result.claimed:
            result.write_terminal((result.header + f"Result: interrupted\nEnd UTC: {utc()}\n"
                                   f"Exit code: {code}\n").encode("utf-8", errors="backslashreplace"), code)
    finally:
        result.finalizing = True
        if CLEANUP_FAILURES is None:
            CLEANUP_FAILURES = []
        # A signal can escape an exception handler before it starts finalizing.
        if result.claimed and result.saved is None:
            if result.signal_code is not None:
                result.write_terminal((result.header + f"Result: interrupted\nEnd UTC: {utc()}\n"
                                       f"Exit code: {result.signal_code}\n").encode(
                                           "utf-8", errors="backslashreplace"), result.signal_code)
            else:
                result.refused("launcher ended without a final result")
        if result.lock is not None:
            # Keep ownership through close hooks and the last status update.
            try:
                held_lock = os.dup(result.lock.fileno())
            except (OSError, ValueError):
                held_lock = None
            try:
                cleanup_step("result lock close", result.lock.close)
                result.finish()
            finally:
                # The file is final. Signals after this point cannot change its status.
                for sig in previous_handlers:
                    signal.signal(sig, signal.SIG_IGN)
                if held_lock is not None:
                    cleanup_step("result lock release", os.close, held_lock)
        else:
            for sig in previous_handlers:
                signal.signal(sig, signal.SIG_IGN)
    if result.rendered is not None:
        header = result.rendered.split(b"\n\n", 1)[0]
        rendered_signal = re.search(rb"^Signal: (\d+)$", header, re.MULTILINE)
        if rendered_signal is not None:
            return 128 + int(rendered_signal[1])
        code = result.code
    return 3 if code == 0 and CLEANUP_FAILURES else code


def check_claude_web_configuration():
    """Reject local policy that can defeat the web session's restrictions.

    Each policy location has a test override; never inspect remote policy or its
    caches here. Keep this check entirely outside launches without --web.
    """
    system = Path("/Library/Application Support/ClaudeCode" if sys.platform == "darwin"
                  else r"C:\Program Files\ClaudeCode" if sys.platform == "win32"
                  else "/etc/claude-code")
    locations = {
        "CLAUDE_MANAGED_SETTINGS": system / "managed-settings.json",
        "CLAUDE_MANAGED_DROPINS": system / "managed-settings.d",
        "CLAUDE_MANAGED_MCP": system / "managed-mcp.json",
    }
    if sys.platform == "darwin":
        preferences = Path("/Library/Managed Preferences")
        import pwd
        locations["CLAUDE_MANAGED_PREFERENCES"] = preferences / "com.anthropic.claudecode.plist"
        locations["CLAUDE_USER_MANAGED_PREFERENCES"] = (
            preferences / pwd.getpwuid(os.getuid()).pw_name / "com.anthropic.claudecode.plist")
    for name, default in locations.items():
        path = Path(os.environ.get("AGENT_WEB_" + name, str(default))).expanduser()
        try:
            path.lstat()
        except FileNotFoundError:
            continue
        except OSError as error:
            raise ValueError(f"Cannot inspect local claude policy {path}: {error}") from error
        raise ValueError(f"Local claude managed/system configuration exists: {path}")


def clear_git_context():
    # A caller such as a hook can export an index or work tree that takes
    # precedence over -C. Drop repository-local and command-line overrides
    # before *any* child, including preflight, cleanup and the agent itself.
    # Preserve user/system config locations, transport and author settings.
    local = {
        "GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_IMPLICIT_WORK_TREE",
        "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_QUARANTINE_PATH", "GIT_NAMESPACE", "GIT_GRAFT_FILE", "GIT_SHALLOW_FILE",
        "GIT_NO_REPLACE_OBJECTS", "GIT_REPLACE_REF_BASE", "GIT_PREFIX",
        "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT",
        "GIT_ATTR_SOURCE", "GIT_LITERAL_PATHSPECS", "GIT_GLOB_PATHSPECS",
        "GIT_NOGLOB_PATHSPECS", "GIT_ICASE_PATHSPECS",
    }
    for key in list(os.environ):
        if key in local or key.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")):
            del os.environ[key]


def launch(parser, args, result):
    clear_git_context()
    global CLEANUP_FAILURES
    if args.web and args.role != "investigator":
        parser.error("--web is allowed only for investigators")
    if args.web and args.family != "claude":
        parser.error("Web research is available for the Claude family only")
    if args.web:
        result.header += "Web access: requested\n"
    if (args.before is not None or args.clean_checkout) and args.role != "verifier":
        parser.error("--before and --clean-checkout are allowed only for verifiers")
    if args.network and args.role not in ("builder", "verifier"):
        parser.error("--network is allowed for only builder and verifier roles")
    if args.network and args.family != "codex":
        parser.error("--network is supported only for the codex family")
    if args.writable and args.role not in ("builder", "verifier"):
        parser.error("--writable is allowed for only builder and verifier roles")
    if args.writable and args.family != "codex":
        parser.error("--writable is supported only for the codex family")
    review = args.role not in ("builder", "investigator")
    # Only investigators without web access may read the private records.
    shielded = args.role != "investigator" or args.web
    if args.timeout is not None and args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.role == "verifier" and args.before is None:
        parser.error("verifier requires --before <commit> or --before none")
    if result.round_error is not None:
        raise result.round_error
    round_header = result.round_header
    result.header += round_header
    brief = args.brief.expanduser().read_text()
    private = Path(args.private).expanduser().resolve()
    repo, out = args.repo.expanduser().resolve(), result.out
    candidate, before_commit, untracked = "", "", []
    if args.role == "verifier":
        try:
            # Not git(): it strips whitespace that can end a folder's name.
            top = subprocess.check_output(["git", "--no-optional-locks", "-C", str(repo), *GIT_CONFIG,
                                           "rev-parse", "--show-toplevel"])
            repo = Path(os.fsdecode(top.removesuffix(b"\n"))).resolve()
            candidate = git(repo, "rev-parse", "--verify", "HEAD^{commit}")
        except subprocess.CalledProcessError:
            parser.error("commit first: verifier requires a committed candidate")
        # Check both paths: the index may differ even if the worktree matches HEAD.
        # diff can refresh the index even with --no-optional-locks. Use a copy
        # outside the source tree, including for refusal before leasing a slot.
        with tempfile.NamedTemporaryFile(prefix="agent-index-") as check:
            index = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-path", "index"))
            env = dict(os.environ, GIT_INDEX_FILE=check.name)
            if index.exists():
                shutil.copyfile(index, env["GIT_INDEX_FILE"])
            else:
                Path(check.name).unlink()
                git(repo, "read-tree", "--empty", env=env)
            flagged = []
            for entry in git(repo, "ls-files", "-v", "-z", env=env, text=False).split(b"\0"):
                if not entry:
                    continue
                flag, path = entry[:1], entry[2:]
                if (flag == b"S" or flag.islower()) and (
                        flag.lower() != b"s" or os.path.lexists(repo / os.fsdecode(path))):
                    flagged.append(path)
            if flagged:
                # Clear flags only in the copy. Absent sparse files stay skipped.
                for flag in ("--no-skip-worktree", "--no-assume-unchanged"):
                    git(repo, "update-index", flag, "-z", "--stdin", env=env,
                        input=b"\0".join(flagged) + b"\0", text=False)
            staged = set(git(repo, "diff", "--cached", "--ignore-submodules=untracked", "--name-only", "-z", candidate, "--",
                             env=env, text=False).split(b"\0")) - {b""}
            changes = git(repo, "diff", "--raw", "--no-renames", "--ignore-submodules=untracked", "-z",
                          candidate, "--", env=env, text=False).split(b"\0")
            changed, structural = set(), set()
            for header, path in zip(changes[::2], changes[1::2]):
                changed.add(path)
                old_mode, new_mode = header.split()[:2]
                if old_mode[1:] != new_mode or b"160000" in (old_mode[1:], new_mode):
                    structural.add(path)
            # Some committed blobs look dirty even in a fresh checkout. Accept
            # those only when their bytes match checkout conversion. Git judges
            # source mode changes and gitlinks; full permissions/hardlink counts
            # are slot checks, not conditions on the user's working tree.
            dirty = staged or structural or (changed and checkout_mismatches(repo, paths=changed, source=True))
            if dirty:
                parser.error("commit first: verifier requires tracked files to match HEAD: "
                             + ", ".join(os.fsdecode(path) for path in sorted(dirty)))
        untracked = [os.fsdecode(path) for path in git(
            repo, "ls-files", "--others", "--exclude-standard", "--full-name", "-z", text=False).split(b"\0") if path and not result.artifact(repo / os.fsdecode(path))]
        if args.before != "none":
            before_commit = git(repo, "rev-parse", "--verify", args.before + "^{commit}")
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    if not cache.is_absolute():
        cache = Path.home() / ".cache"
    roots = [path.expanduser().resolve() for path in args.writable]
    # Verifiers run a project's held-out checks; investigators change nothing.
    hidden = (hidden_folders(repo, private, args.method.expanduser().resolve(), cache)
              if args.role in ("builder", "challenger", "reviewer") else [])
    for path in roots:
        if any(path.is_relative_to(folder) or folder.is_relative_to(path) for folder in hidden):
            parser.error(f"unsafe --writable root {path}: must not open a hidden folder")
        if (path in (Path("/"), Path.home().resolve()) or path.is_relative_to(private)
                or private.is_relative_to(path)):
            parser.error(f"unsafe --writable root {path}: must not open home or the private folder")
        if args.role == "verifier" and (path.is_relative_to(repo) or repo.is_relative_to(path)):
            parser.error(f"unsafe --writable root {path}: must not open the verifier's repository")
        if any(path.is_relative_to(root) or root.is_relative_to(path)
               for root in ((cache / "am").resolve(), (cache / "am-pool").resolve())):
            parser.error(f"unsafe --writable root {path}: must not open launcher sessions or checkout pools")
    private_forms = {args.private, str(Path(args.private).expanduser()), str(private)}
    if private.is_relative_to(Path.home()):
        private_forms.add("~/" + str(private.relative_to(Path.home())))
    if shielded and any(path in brief for path in private_forms):
        parser.error("brief contains the private folder path")
    notes, notes_header = "", ""
    if args.role in ("builder", "verifier"):
        notes, summary = worker_notes(repo, private, private_forms, args.role, args.family)
        notes_header = f"Worker notes: {header_value(summary)}\n"
        result.header += notes_header
    method = args.method.expanduser().resolve()
    check_entries(repo, args.method, args.private)
    prompt = (method / "roles" / f"{args.role}.md").read_text()
    if args.role == "verifier":
        prompt += "\n" + (method / "guides/verification.md").read_text()
    prompt += "\n---\n" + brief
    if notes:
        prompt += ("\n## Project notes for this session's environment, supplied by the orchestrator\n"
                   + notes)
    model = (os.environ.get(f"AGENT_{args.family.upper()}_MODEL")
             or ("claude-opus-5-6" if args.family == "claude" else "gpt-6.2-sol"))
    executable = os.environ.get(f"AGENT_{args.family.upper()}_CMD") or args.family
    found = shutil.which(executable)
    if found is None:
        return result.refused(f"Cannot find agent executable: {executable}")
    executable = os.path.abspath(found)
    shield = ("none (investigator)" if not shielded else
              "private folder denied (codex permission profile)" if args.family == "codex" else
              "private folder hidden (bwrap)")
    if hidden:
        shield += "\nHidden folders: " + header_value(", ".join(map(str, hidden)))
    session_paths = []
    if shielded:
        runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}").resolve()
        session_paths = [path for path in (runtime, Path("/tmp/.X11-unix")) if path.exists()]
    sign_ins = sign_in_folders([Path.home().resolve(), repo, method, private, cache.resolve(), *roots],
                               [private, *session_paths, *hidden] if shielded else [])
    if sign_ins:
        shield += "\nSign-ins hidden: " + header_value(", ".join(map(str, sign_ins)))
    result.header += f"Shield: {shield}\n"
    if args.web:
        check_claude_web_configuration()
    bwrap_prefix = []
    if (shielded or sign_ins) and args.family == "codex":
        config_path = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
        try:
            with config_path.open("rb") as config_file:
                config = tomllib.load(config_file)
        except FileNotFoundError:
            config = {}
        # A legacy sandbox mode overrides permission profiles, including when
        # selected through a user profile. Refuse rather than lose the deny.
        if "sandbox_mode" in config or any("sandbox_mode" in profile
                for profile in config.get("profiles", {}).values()):
            return result.refused(
                f"Codex config sets sandbox_mode: {config_path}; "
                f"it would override the {'private-folder' if shielded else 'sign-in'} deny. Remove sandbox_mode from "
                "config.toml and all profiles. For full access, start the Codex orchestrator "
                "with codex -s danger-full-access -a never on its own command line, "
                "never in config.toml or a profile.")
    if (shielded or sign_ins) and (args.family == "claude" or (args.role == "verifier" and git(
            repo, "ls-tree", candidate, "--", ".agents/preflight"))):
        purpose = "private folder" if shielded else "sign-in"
        bwrap = shutil.which("bwrap")
        if bwrap is None:
            return result.refused(f"Cannot find bwrap for {purpose} shield")
        bwrap_prefix = [os.path.abspath(bwrap), "--unshare-user", "--unshare-pid", "--dev-bind", "/", "/",
                         "--proc", "/proc"]
        if shielded:
            bwrap_prefix += ["--tmpfs", str(private), "--remount-ro", str(private)]
            for path in [*session_paths, *(path for path in (
                    Path(f"/tmp/cc-daemon-{os.getuid()}"), Path(f"/tmp/codex-daemon-{os.getuid()}"),
                    Path.home() / ".codex/ipc") if path.exists())]:
                bwrap_prefix += ["--tmpfs", str(path)]
        # Last, so that a listed folder the mounts above also cover ends read-only.
        for path in [*hidden, *sign_ins]:
            bwrap_prefix += (["--tmpfs", str(path), "--remount-ro", str(path)] if path.is_dir()
                             else ["--ro-bind", "/dev/null", str(path)])
        # Unset inside bwrap: the outer systemd-run scope keeps its environment.
        for name in ("DBUS_SESSION_BUS_ADDRESS", "DISPLAY", "WAYLAND_DISPLAY",
                     "HYPRLAND_INSTANCE_SIGNATURE", "SSH_AUTH_SOCK") if shielded else ():
            bwrap_prefix += ["--unsetenv", name]
        bwrap_prefix += ["--cap-drop", "ALL", "--die-with-parent", "--"]
        probe = subprocess.run([*bwrap_prefix, "true"], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if probe.returncode:
            return result.refused(f"{purpose.capitalize()} shield probe failed: "
                                  + (probe.stderr.strip() or f"exit {probe.returncode}"))
    restricted = args.family == "codex" and args.role in ("challenger", "reviewer")
    environment = ("restricted; discovery did not run"
                   if restricted else "user configuration without plugins and apps")
    start, snapshot, code = result.start, "", 1
    writes = "unavailable"
    skipped = []
    checkout_note, before_note = "", ""
    source_check = ""
    source_failed = False
    pinned_sources = []
    untracked_note = ""
    if args.role == "verifier":
        untracked_note = "Untracked files left out: " + (", ".join(ascii(path) for path in untracked[:20]) or "none")
        if len(untracked) > 20:
            untracked_note += f"; {len(untracked) - 20} more"
    before = None
    leases = []
    admission = wait_for_room() if args.role in ("builder", "verifier") else ""
    if admission:
        result.header += header_value(admission) + "\n"
    try:
        remove_unused_storage(cache)
    except Exception as error:
        diagnostic(f"Storage cleanup failed: {error}")
    root = cache / "am"
    try:
        root.mkdir(parents=True, exist_ok=True)
        initial_io = write_bytes()
        session = SessionFolder(prefix="", dir=root)
    except OSError as error:
        return result.refused(f"Cannot create session folder under {root}: {error}")
    try:
        temp = Path(session.name).resolve()
        # Held until this process ends; storage cleanup never removes a locked folder.
        session_lock = os.open(temp, os.O_RDONLY | os.O_DIRECTORY)
        fcntl.flock(session_lock, fcntl.LOCK_SH)
        try:
            os.close(os.open(temp / ".am-session", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600))
        except OSError as error:
            diagnostic(f"Session folder not marked for storage cleanup: {error}")
        temporary = temp / "tmp"
        try:
            temporary.mkdir()
        except OSError as error:
            return result.refused(f"Cannot create session temporary folder {temporary}: {error}")
        length = len(os.fsencode(temporary))
        if length > 62:
            diagnostic(f"Warning: TMPDIR is {length} bytes; programs such as Chromium may fail "
                       "to create Unix sockets in it above 62 bytes; starting anyway")
        agent_env = {name: value for name, value in os.environ.items() if not sign_in_variable(name)}
        agent_env.update(TMPDIR=str(temporary), TMP=str(temporary), TEMP=str(temporary))
        registry = temporary / "gradle-daemons"
        if not re.search(r"[\s'\"\\$`;&|<>(){}*?\[\]]", str(registry)):
            agent_env["GRADLE_OPTS"] = " ".join(filter(None, (
                agent_env.get("GRADLE_OPTS"), f"-Dorg.gradle.daemon.registry.base={registry}")))
        else:
            diagnostic("session Gradle registry not set: path has characters GRADLE_OPTS "
                       "cannot carry; daemons may be shared")
        work, answer, source = temp / "work", temp / "answer", temp / "evidence"
        process = None
        agent_started = False
        preflight = "none"
        preflight_log = None
        guarded = False
        systemd = shutil.which("systemd-run")
        expand_environment = oom_policy = False
        if systemd:
            try:
                help_result = subprocess.run([systemd, "--help"], stdout=subprocess.PIPE,
                                             stderr=subprocess.DEVNULL, text=True)
                expand_environment = (help_result.returncode == 0
                                      and "--expand-environment" in help_result.stdout)
                # Scopes know OOMPolicy since systemd 253. Earlier ones never end a scope for a kill.
                version = subprocess.run([systemd, "--version"], stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, text=True).stdout.split()
                oom_policy = len(version) > 1 and version[1].isdecimal() and int(version[1]) >= 253
            except (OSError, subprocess.SubprocessError):
                pass
        unit = f"agent-{args.role}-{temp.name}.scope" if systemd else ""
        # A hard limit ends the largest program of a runaway session. A lower MemoryHigh beside it
        # would only slow that program down. "continue" keeps the rest of the session running.
        memory_max = os.environ.get("AGENT_SESSION_MEMORY_MAX", SESSION_MEMORY_MAX)
        matched = re.fullmatch(r"([1-9][0-9]{0,15})([KMGT]?)", memory_max)
        if not matched or int(matched[1]) * 1024 ** " KMGT".index(matched[2] or " ") > 1024**5:
            diagnostic(f"AGENT_SESSION_MEMORY_MAX is invalid ({ascii(memory_max)}); "
                       f"using the default {SESSION_MEMORY_MAX}")
            memory_max = SESSION_MEMORY_MAX
            matched = re.fullmatch(r"([0-9]+)([KMGT]?)", memory_max)
        swap_max = int(matched[1]) * 1024 ** " KMGT".index(matched[2] or " ") // 4
        limits = ["-p", f"MemoryMax={memory_max}", "-p", f"MemorySwapMax={swap_max}"]
        if oom_policy:
            limits += ["-p", "OOMPolicy=continue"]
        def update_header():
            result.header = (f"Role: {args.role}\nFamily: {args.family}\nModel: {header_value(model)}\n"
                             + round_header
                             + notes_header
                             + f"Executable: {header_value(executable)}\n"
                             + f"Shield: {shield}\n"
                             + ("Web access: requested\n" if args.web else "")
                             + (f"Requested sandbox: {'workspace-write' if args.role in ('builder', 'verifier') else 'read-only'}\n"
                                f"Network: {'on' if args.network else 'not requested (user config applies)'}\n"
                                f"Requested environment: {header_value(environment)}\n" if args.family == "codex" else "")
                             + ("Requested sandbox: read-only tools (no shell)\n"
                                "Requested environment: safe mode; no user/project/local settings; user/project/plugin hooks disabled; strict MCP configuration\n"
                                if args.web and args.family == "claude" else "")
                             + f"Author family: {args.author_family or ''}\n"
                             f"Same-family reason: {header_value(args.same_family_reason or '')}\n"
                             f"Scope: {header_value(unit or 'none')}\n"
                             + (f"Snapshot commit: {snapshot}\n" if review else "")
                             + (header_value(checkout_note) + "\n" if checkout_note else "")
                             + (header_value(before_note) + "\n" if before_note else "")
                             + (f"Source check: {header_value(source_check)}\n" if source_check else "")
                             + (f"Preflight: {header_value(preflight)}\n" if args.role == "verifier" else "")
                             + (header_value(untracked_note) + "\n" if untracked_note else "")
                             + (header_value(admission) + "\n" if admission else "")
                             + (f"Skipped untracked (>5 MB): {header_value(', '.join(skipped))}\n" if skipped else "")
                             + f"Write bytes: {writes}\nStart UTC: {start}\n")
        update_header()
        def supervised(command):
            if unit:
                command = [systemd, "--user", "--scope", "--quiet", "--collect",
                           *(["--expand-environment=no"] if expand_environment else []),
                           "--slice=agents.slice", f"--unit={unit}", *limits,
                           "--", *command]
            else:
                diagnostic("systemd-run unavailable; running without a scope")
            if guarded:
                command = [sys.executable, "-I", "-c", LEASE_GUARD, str(Path(__file__).resolve()),
                           str(repo), str(temp), str(os.getpid()), *command]
            return command
        try:
            cwd = repo
            if args.role == "verifier":
                snapshot = candidate
                update_header()
                work, note, reserved = lease_checkout(repo, cache, candidate, work, leases, args.clean_checkout,
                                                      untracked, before_commit)
                checkout_note = "Checkout: " + note
                update_header()
                prompt += f"\nSnapshot commit: {snapshot}\n{checkout_note}\n{untracked_note}\n"
                prompt += ("The launcher checks afterwards that the candidate's tracked files, index and HEAD "
                           "are unchanged and fails the result otherwise.\n")
                if before_commit:
                    before, note, _ = lease_checkout(repo, cache, before_commit, temp / "before", leases,
                                                     args.clean_checkout, untracked, reserved=reserved)
                    before_note = f"Before checkout: {before} ({before_commit}); {note}"
                    update_header()
                    prompt += "\n" + before_note + "\nUse this writable checkout for the before state.\n"
                else:
                    before_note = "Before checkout: none (--before none)"
                    update_header()
                    prompt += "\n" + before_note + "\n"
                cwd = work
                lease_fds = tuple(lock.fileno() for lock in leases)
                pinned_sources = [("candidate", work, candidate, pin_checkout(work, lease_fds))]
                if before is not None:
                    pinned_sources.append(("before", before, before_commit, pin_checkout(before, lease_fds)))
            elif review:
                env = dict(os.environ, GIT_INDEX_FILE=str(temp / "index"))
                try:
                    head = git(repo, "rev-parse", "--verify", "-q", "HEAD")
                except subprocess.CalledProcessError:
                    head = ""
                index = Path(git(repo, "rev-parse", "--git-path", "index"))
                if not index.is_absolute():
                    index = repo / index
                if index.exists():
                    shutil.copyfile(index, temp / "index")
                else:
                    git(repo, "read-tree", head or "--empty", env=env)
                git(repo, "add", "-u", env=env)
                artifacts = [raw for raw in git(repo, "ls-files", "-z", env=env, text=False).split(b"\0")
                             if raw and result.artifact(repo / os.fsdecode(raw))]
                if artifacts:
                    git(repo, "update-index", "--force-remove", "-z", "--stdin", env=env,
                        input=b"\0".join(artifacts) + b"\0", text=False)
                untracked = subprocess.check_output(
                    ["git", "-C", str(repo), *GIT_CONFIG, "ls-files", "--others", "--exclude-standard", "-z"],
                    env=env)
                paths = []
                for raw in untracked.split(b"\0"):
                    if not raw:
                        continue
                    path = os.fsdecode(raw)
                    if result.artifact(repo / path):
                        continue
                    if (repo / path).lstat().st_size > 5 * 1024 * 1024:
                        skipped.append(path)
                        update_header()
                    else:
                        paths.append(path)
                if paths:
                    git(repo, "--literal-pathspecs", "add", "--pathspec-from-file=-",
                        "--pathspec-file-nul", env=env, input="\0".join(paths) + "\0")
                tree = git(repo, "write-tree", env=env)
                for kind in ("AUTHOR", "COMMITTER"):
                    env.setdefault(f"GIT_{kind}_NAME", "Agent snapshot")
                    env.setdefault(f"GIT_{kind}_EMAIL", "snapshot@localhost")
                snapshot = git(repo, "commit-tree", tree, *(["-p", head] if head else []),
                               env=env, input="Review snapshot\n")
                git_only = args.family == "codex"
                leave_out = (review_leave_out(repo, private, head, snapshot)
                             if not git_only and not args.full_checkout else [])
                if git_only:
                    checkout_note = "Checkout: Git-only (root AGENTS.md and CLAUDE.md)"
                elif args.full_checkout:
                    checkout_note = "Checkout: full (--full-checkout)"
                elif leave_out:
                    base = head or git(repo, "hash-object", "-t", "tree", "--stdin", input="")
                    changed = [os.fsdecode(raw) for raw in git(
                        repo, "diff", "--no-renames", "--name-only", "-z", base, snapshot,
                        text=False).split(b"\0") if raw]
                    touched = [name for name in changed if any(
                        name == path or name.startswith(path + "/") for path in leave_out)]
                    if touched:
                        checkout_note = (f"Checkout: full because snapshot changes touch leave-out paths "
                                         f"{leave_out!r}: {touched!r}")
                        leave_out = []
                    else:
                        checkout_note = f"Checkout: left-out paths {leave_out!r}"
                update_header()
                if leave_out or git_only:
                    git(repo, "worktree", "add", "--no-checkout", "--detach", str(work), snapshot)
                    git(work, "read-tree", snapshot)
                    if git_only:
                        omitted = b"\0".join(path for path in git(work, "ls-files", "-z", text=False).split(b"\0")
                                             if path and path not in (b"AGENTS.md", b"CLAUDE.md")) + b"\0"
                    else:
                        omitted = git(work, "--literal-pathspecs", "ls-files", "-z", "--",
                                      *leave_out, text=False)
                    git(work, "update-index", "-z", "--skip-worktree", "--stdin",
                        input=omitted, text=False)
                    git(work, "checkout-index", "-a")
                    if any(os.path.lexists(work / path) for path in leave_out):
                        checkout_note = ("Checkout: full because left-out paths were checked out anyway "
                                         "(Git older than 2.37?)")
                        leave_out = []
                else:
                    git(repo, "worktree", "add", "--detach", str(work), snapshot)
                if checkout_note:
                    prompt += "\n" + checkout_note + "\n"
                if git_only:
                    prompt += (f"Read the code through Git: `git show {snapshot}:<path>`, "
                               f"`git grep <pattern> {snapshot}` and `git diff`.\n")
                if leave_out:
                    hint = f" (`git show {snapshot}:<path>`)" if args.family == "codex" else ""
                    prompt += (f"These paths are absent from the file system but present in Git{hint}. "
                               "If your check needs them, say so in your answer.\n")
                cwd = work
            CLEANUP_FAILURES = []
            if args.role == "verifier":
                source.mkdir()
                prompt += (f"\nEvidence folder: {source}; only this folder is kept; "
                           "nothing else in the session folder is kept.\n")
            for path in roots:
                path.mkdir(parents=True, exist_ok=True)
            guarded = bool(leases) or args.role == "verifier"
            if args.role == "verifier":
                inspect = partial(git, work, *CHECKOUT_CONFIG, pass_fds=lease_fds)
                entry = inspect("ls-tree", candidate, "--", ".agents/preflight")
                if entry:
                    preflight = "pending"
                    update_header()
                    mode = entry.split()[0]
                    if mode not in ("100644", "100755"):
                        raise ValueError(".agents/preflight is not a regular file")
                    if mode != "100755":
                        raise ValueError(".agents/preflight is not executable")
                    timeout = float(os.environ.get("AGENT_PREFLIGHT_TIMEOUT", "900"))
                    if not math.isfinite(timeout) or timeout <= 0:
                        raise ValueError("AGENT_PREFLIGHT_TIMEOUT must be positive and finite")
                    # Fresh fallback checkouts need the same descendant supervision
                    # as leased slots, including when the launcher is killed outright.
                    guarded = True
                    preflight = "running"
                    update_header()
                    preflight_log = open_result(out.with_suffix(".log"),
                                                os.O_RDWR | os.O_CREAT | os.O_EXCL, "w+b")
                    started = time.monotonic()
                    result.spawning = True
                    try:
                        process = subprocess.Popen(supervised([*bwrap_prefix, str(work / ".agents/preflight")]),
                                                   cwd=work, env=agent_env, stdin=subprocess.DEVNULL,
                                                   stdout=preflight_log, stderr=preflight_log,
                                                   start_new_session=True,
                                                   pass_fds=tuple(lock.fileno() for lock in leases))
                    finally:
                        result.spawning = False
                    if result.signal_code is not None:
                        raise KeyboardInterrupt(result.signal_code - 128)
                    try:
                        status = process.wait(timeout=timeout)
                        preflight = f"exited {status}"
                    except subprocess.TimeoutExpired:
                        preflight = f"timed out after {timeout:g} s"
                    stop_failures = len(CLEANUP_FAILURES)
                    stop_session(unit, process, guarded=True)
                    if len(CLEANUP_FAILURES) != stop_failures:
                        result.keep_session = True
                        raise ValueError("preflight cleanup failed")
                    process = None
                    update_header()
                    if preflight.startswith("timed out") or status:
                        raise ValueError(f".agents/preflight {preflight}")
                    # Compare both the index and raw checkout bytes to the candidate;
                    # Git status alone can miss assume-unchanged files and conversions.
                    try:
                        paths = inspect("ls-files", "-z", text=False).split(b"\0")
                        check_checkout_parents(work, [path for path in paths if path])
                        changed = (inspect("rev-parse", "HEAD") != candidate
                                   or inspect("rev-parse", "--abbrev-ref", "HEAD") != "HEAD"
                                   or inspect("diff", "--cached", "--ignore-submodules=untracked",
                                              "--name-only", candidate)
                                   or checkout_mismatches(work, lease_fds))
                        changes = inspect("diff", "--raw", "--no-renames",
                                          "--ignore-submodules=untracked", "-z", candidate, text=False).split(b"\0")
                        changed = changed or any(
                            any(mode.lstrip(b":") == b"160000" for mode in header.split()[:2])
                            for header in changes[::2])
                    except (OSError, ValueError, subprocess.CalledProcessError):
                        changed = True
                    if changed:
                        raise ValueError("preflight changed tracked files")
                    preflight = f"passed in {time.monotonic() - started:.3f} s"
                    update_header()
            writable = args.role in ("builder", "verifier")
            if writable:
                prompt += f"\nTemporary folder: {temporary}; removed when the session ends"
                if args.role == "verifier" and not before:
                    prompt += ".\n"
                else:
                    versions = "known-good" if before else "before or known-good"
                    extra = "known-good" if before else "before"
                    prompt += (f"; create {versions} checkouts as shared clones inside it "
                               f"(git clone --quiet --shared --no-checkout . \"$TMPDIR/{extra}\").\n")
            if args.family == "codex":
                effort = os.environ.get("AGENT_CODEX_EFFORT") or "high"
                command = [executable, "exec", "-m", model, "-c", f"model_reasoning_effort={effort}",
                           *CODEX_NO_APPS]
                denied = [*([private, *session_paths, *hidden] if shielded else []), *sign_ins]
                if denied:
                    filesystem = ", ".join(json.dumps(str(path), ensure_ascii=False) + '="deny"'
                                           for path in dict.fromkeys(denied))
                    command += ["-c", 'default_permissions="am-shield"',
                                "-c", 'permissions.am-shield.extends="'
                                + (":workspace" if writable else ":read-only") + '"',
                                "-c", f"permissions.am-shield.filesystem={{{filesystem}}}"]
                else:
                    command += ["-s", "read-only"]
                command += ["-C", str(cwd), "-o", str(answer)]
                for path in [*roots, *([source] if args.role == "verifier" else []),
                             *([before] if before else []),
                             *([temporary] if writable else [])]:
                    command += ["--add-dir", str(path)]
                if args.network:
                    command += ["-c", "permissions.am-shield.network.enabled=true"]
                if restricted:
                    command += ["-c", "skills.include_instructions=false"]
                    result.check_folder(create=True)
                    with open_result(out.with_suffix(".log"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, "wb") as log:
                        environment = "restricted; MCP discovery did not complete"
                        update_header()
                        for attempt in range(2):
                            failures = len(CLEANUP_FAILURES)
                            servers, reason = discover_servers(executable, cwd, agent_env,
                                                               min(30, args.timeout or 30), log, result)
                            if len(CLEANUP_FAILURES) != failures:
                                reason = "MCP discovery cleanup failed: " + "; ".join(CLEANUP_FAILURES[failures:])
                                break
                            if not reason:
                                break
                    environment = "restricted"
                    if reason:
                        environment += f"; {reason}"
                        update_header()
                        raise ValueError(reason)
                    unsupported = []
                    for name in servers:
                        if re.fullmatch(r"[A-Za-z0-9_-]+", name):
                            command += ["-c", f"mcp_servers.{name}.enabled=false"]
                        else:
                            unsupported.append(ascii(name))
                    if unsupported:
                        reason = f"unsupported server names: {', '.join(unsupported)}"
                        environment += f"; {reason}"
                        update_header()
                        raise ValueError(reason)
                command += ["-"]
            else:
                denied = [*([private, *hidden] if shielded else []), *sign_ins]
                settings = {"permissions": {"deny": [f"{tool}(/{path}{'' if path.is_file() else '/**'})"
                                                     for path in denied for tool in ("Read", "Edit")]}}
                tools = "Read,Grep,Glob,Bash,Write,Edit" if writable else "Read,Grep,Glob"
                if args.web:
                    tools += ",WebSearch,WebFetch"
                    # Empty sources exclude command helpers and plugin settings;
                    # safe mode also excludes installed customizations. Disable
                    # hooks from user, project and plugin customizations.
                    settings["disableAllHooks"] = True
                command = [executable, "-p", "--model", model, "--output-format", "text",
                           "--settings", json.dumps(settings), "--allowedTools",
                           tools, "--tools", tools, "--strict-mcp-config"]
                if args.web:
                    command += ["--setting-sources", "", "--safe-mode", "--no-chrome"]
                if args.role == "verifier":
                    command += ["--add-dir", str(source)]
                    if before:
                        command += ["--add-dir", str(before)]
                if writable:
                    command += ["--add-dir", str(temporary)]
            command = supervised([*(bwrap_prefix if args.family == "claude" else []), *command])
            update_header()
            if args.family == "codex" and preflight_log is not None:
                with open_result(answer, os.O_WRONLY | os.O_CREAT | os.O_EXCL, "wb"):
                    pass
            with (open_result(answer, os.O_WRONLY | os.O_CREAT
                              | (os.O_EXCL if preflight_log is not None else os.O_TRUNC), "wb")
                  if args.family == "claude" else open(os.devnull, "wb")) as stdout:
                result.check_folder(create=True)
                log_flags = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if restricted else os.O_TRUNC)
                # Reopen the held inode, not a path preflight could replace with
                # a link. The agent must never inherit the read/write descriptor.
                with (os.fdopen(os.open(f"/proc/self/fd/{preflight_log.fileno()}",
                                       os.O_WRONLY | os.O_APPEND), "ab")
                      if preflight_log is not None else
                      open_result(out.with_suffix(".log"), log_flags, "ab" if restricted else "wb")) as log:
                    # Defer signals until Popen returns the identity needed to stop
                    # the child, including a signal delivered inside Popen itself.
                    result.spawning = True
                    try:
                        process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=stdout,
                                                   stderr=log, start_new_session=True,
                                                   # Only the sandboxed session: preflight and MCP
                                                   # discovery run outside it and may use the GPU.
                                                   env=(agent_env | software_graphics()
                                                        if args.family == "codex" else agent_env),
                                                   pass_fds=tuple(lock.fileno() for lock in leases))
                        agent_started = True
                    finally:
                        result.spawning = False
                if result.signal_code is not None:
                    raise KeyboardInterrupt(result.signal_code - 128)
                try:
                    process.communicate(prompt.encode(), timeout=args.timeout)
                    code = process.returncode
                except subprocess.TimeoutExpired:
                    code = 124
        except KeyboardInterrupt as error:
            result.finalizing = True
            code = 128 + (error.args[0] if error.args else signal.SIGINT)
            if not agent_started:
                result.write_terminal((result.header + f"Result: interrupted\nEnd UTC: {utc()}\n"
                                       f"Exit code: {code}\n").encode("utf-8", errors="backslashreplace"), code)
        except Exception as error:
            result.finalizing = True
            if not agent_started:
                tail = ""
                if preflight_log is not None:
                    try:
                        preflight_log.seek(0)
                        tail = b"".join(deque(preflight_log, maxlen=50)).decode("utf-8", errors="replace")
                    except Exception as log_error:
                        diagnostic(f"Cannot read preflight output: {log_error}")
                code = result.refused(str(error) or type(error).__name__, tail)
            else:
                diagnostic(f"Session failed: {error}")
                code = 127 if isinstance(error, FileNotFoundError) else 1
        finally:
            # Record late signals without interrupting saving or cleanup.
            result.finalizing = True
            if CLEANUP_FAILURES is None:
                CLEANUP_FAILURES = []
            stop_failures = len(CLEANUP_FAILURES)
            if process is not None:
                cleanup_step("stop session", stop_session, unit, process, guarded=guarded)
            stop_failed = len(CLEANUP_FAILURES) != stop_failures
            if stop_failed:
                result.keep_session = True
                if args.role == "verifier":
                    result.evidence_note = f"left in {evidence_folder(source)}"
                cleanup_failed("session retention", f"stopping agent failed; session folder kept at {temp}"
                               + (f"; evidence left in {evidence_folder(source)}" if args.role == "verifier" else ""))
            if agent_started and args.role == "verifier":
                findings = []
                for label, path, commit, pinned in pinned_sources:
                    if stop_failed:
                        state, details, untracked_paths = "unconfirmed", ["stopping agent failed"], []
                    else:
                        state, details, untracked_paths = check_verifier_source(path, commit, pinned, lease_fds)
                    source_failed |= label == "candidate" and state != "unchanged"
                    detail = ", ".join(ascii(item) for item in details)
                    if len(detail) > 1024:
                        detail = detail[:1021] + "..."
                    workspace = " (workspace)" if label == "before" and state != "unchanged" else ""
                    findings.append(f"{label} {state}{workspace} ({path})" + (": " + detail if details else ""))
                    if untracked_paths:
                        detail = ", ".join(ascii(item) for item in untracked_paths)
                        findings[-1] += "; untracked: " + (detail[:1021] + "..." if len(detail) > 1024 else detail)
                if before is None:
                    findings.append("before not applicable")
                source_check = "; ".join(findings)
                update_header()
            try:
                if agent_started:
                    answer_bytes = None
                    try:
                        try:
                            with open_result(answer, os.O_RDONLY, "rb") as stream:
                                if os.fstat(stream.fileno()).st_nlink != 1:
                                    raise OSError("the answer file has more than one hard link")
                                answer_bytes = stream.read()
                        except FileNotFoundError:
                            answer_bytes = b""
                        if not answer_bytes.decode("utf-8", errors="replace").strip():
                            diagnostic("Session failed: agent produced no non-empty answer.")
                            code = code or 1
                        end = utc()
                        final_io = write_bytes()
                        writes = (f"{(final_io - initial_io) / 1024**2:.1f} MiB"
                                  if initial_io is not None and final_io is not None else "unavailable")
                        update_header()
                        header = result.header + ("Result: source check failed\n" if source_failed else "")
                        header += f"End UTC: {end}\nExit code: {code}\n\n"
                        result.check_folder(create=True)
                        result.save(header, answer_bytes, 4 if source_failed else code)
                        if source_failed:
                            code = 4
                        if args.role == "verifier" and not stop_failed:
                            evidence = out.with_name(out.stem + "-evidence")
                            try:
                                omitted = copy_evidence(source, evidence)
                                if omitted:
                                    result.evidence_note = f"omitted {omitted} special entries"
                            except Exception as error:
                                result.keep_session = True
                                result.evidence_note = f"left in {evidence_folder(source)}"
                                cleanup_failed(f"evidence copy {evidence}", error)
                                diagnostic(f"Session folder kept at {temp}; evidence left in {evidence_folder(source)}")
                    except Exception as error:
                        if result.saved is not None:
                            raise
                        code = result.cannot_save(error, answer, 4 if source_failed else 1)
                if code:
                    try:
                        result.check_folder()
                        with open_result(out.with_suffix(".log"), os.O_RDONLY, "rb") as log:
                            if os.fstat(log.fileno()).st_nlink != 1:
                                raise OSError(f"hard-linked session log: {out.with_suffix('.log')}")
                            diagnostic(b"".join(deque(log, maxlen=20)), end="")
                    except FileNotFoundError:
                        pass
                    except Exception as error:
                        cleanup_failed("session log tail", error)
            finally:
                if preflight_log is not None:
                    cleanup_step("preflight log close", preflight_log.close)
                # Registered worktrees can be part of the evidence we're retaining.
                if not result.keep_session:
                    cleanup_step("session worktrees", cleanup_worktrees, repo, temp)
    finally:
        if CLEANUP_FAILURES is None:
            CLEANUP_FAILURES = []
        for lock in leases:
            cleanup_step("lease close", lock.close)
        if result.keep_session:
            session._finalizer.detach()
        else:
            cleanup_step(f"temporary folder {session.name}", session.cleanup)
        result.finish()
    return 3 if code == 0 and result.saved is not None and CLEANUP_FAILURES else code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt as error:
        sys.exit(128 + (error.args[0] if error.args else signal.SIGINT))
    except (OSError, subprocess.CalledProcessError) as error:
        diagnostic(f"Launcher failed: {error}")
        sys.exit(1)
