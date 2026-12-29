"""Tell which other session owns a folder, so the hooks can stop a write into another session's project.

Usage: python3 -I scripts/project_owner.py <session id> <absolute path> [<absolute path> ...]
Prints the owner's session name for the first path that another session owns, prints nothing otherwise. Exit code 0.
Callers: scripts/scope-gate.sh (Write, Edit) and scripts/git_guard_ext.py (git commit). Both treat a missing file, a
non-zero exit and a timeout as "nothing printed".

Table: $HOME/.claude/config/session-projects.txt, one line per session: `session name | folder | folder ...` (UTF-8, `#` lines
and blank lines skipped, cells that are not absolute paths ignored, a line without folders is allowed).
A path belongs to the longest listed folder that holds it. A path inside a git worktree counts as the root of its original
repository. Unknown means not owned: no table, unknown session name, session without a line, no folder that holds the path.
This stops mistakes, it is no security boundary. It only reads and keeps no state.
REF: intent/2026-12-28-other-project-write-guard.md
"""
import json
import os
import sys

MAX_SESSION_BYTES = 65536


def session_name(session_id, folder):
    names = []
    for entry in os.scandir(folder):
        if not entry.name.endswith(".json") or not entry.is_file(follow_symlinks=False) or entry.stat().st_size > MAX_SESSION_BYTES:
            continue
        try:
            with open(entry.path, "rb") as f:
                data = json.load(f)
        except (OSError, ValueError, RecursionError):
            continue
        if isinstance(data, dict) and data.get("sessionId") == session_id:
            names.append(data.get("name"))
    if names and isinstance(names[0], str) and all(n == names[0] for n in names):
        return names[0]
    return None


def first_line(path):
    with open(path, encoding="utf-8", errors="surrogateescape") as f:
        return f.readline().rstrip("\n")


def original_place(path):
    """REF: find_repo_root and main_git_dir in scripts/scope-gate.sh (same reading of .git files, no git call)."""
    here = path
    while True:
        mark = os.path.join(here, ".git")
        if os.path.isdir(mark):
            if os.path.isfile(f"{mark}/HEAD") and os.path.isdir(f"{mark}/objects") and os.path.isdir(f"{mark}/refs"):
                return path
        elif os.path.isfile(mark) and first_line(mark).startswith("gitdir: "):
            git_dir = os.path.realpath(os.path.join(here, first_line(mark)[len("gitdir: "):]))
            holder = os.path.dirname(git_dir)
            if os.path.basename(holder) != "worktrees" or not os.path.isfile(f"{git_dir}/gitdir"):
                return path
            # WHY: a worktree folder copied or moved by hand no longer matches its record, so its owner is unknown (main_git_dir in scripts/scope-gate.sh rejects it too)
            if os.path.realpath(os.path.dirname(os.path.join(git_dir, first_line(f"{git_dir}/gitdir")))) != here:
                return None
            common = os.path.dirname(holder)
            return os.path.dirname(common) if os.path.basename(common) == ".git" else common
        if here == os.path.dirname(here):
            return path
        here = os.path.dirname(here)


def read_table(path):
    names, folders = set(), []
    with open(path, encoding="utf-8") as f:
        for line in f:
            name, *cells = [c.strip() for c in line.split("|")]
            if name and not name.startswith("#"):
                names.add(name)
                folders += [(os.path.realpath(c), name) for c in cells if os.path.isabs(c)]
    return names, folders


def foreign_owner(session_id, path):
    base = os.path.expanduser("~/.claude")
    try:
        names, folders = read_table(f"{base}/config/session-projects.txt")
        me = session_name(session_id, f"{base}/sessions") if session_id and os.path.isabs(path) else None
        place = original_place(os.path.realpath(path)) if me in names else None
    except (OSError, ValueError):
        return None
    if not place:
        return None
    holding = [(len(folder), name) for folder, name in folders if f"{place}/".startswith(folder.rstrip("/") + "/")]
    owners = [name for size, name in holding if size == max(holding)[0]]
    return None if me in owners else " · ".join(dict.fromkeys(owners)) or None


def main():
    for path in sys.argv[2:]:
        owner = foreign_owner(sys.argv[1], path)
        if owner:
            sys.stdout.buffer.write(owner.encode() + b"\n")
            break


if __name__ == "__main__":
    main()
