"""Project memory v2. Python 3.9+. Only 'save' modifies the project."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time

LIMIT = 8 * 1024 * 1024
SKIP = {".git", ".venv", "venv", "__pycache__", "node_modules", ".pytest_cache", ".mypy_cache"}
CORE = ["MEMORY.md", "PITFALLS.md", "RUNS.md", "EVIDENCE.md", "handoffs/INDEX.md"]
MEM = ".project-memory"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")


def linked(path):
    try:
        s = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s, "st_file_attributes", 0) & 1024)


def safe(base, name):
    rel = Path(name)
    if not rel.parts or rel.anchor or ".." in rel.parts or ":" in name:
        raise ValueError(f"invalid relative path {name!r}")
    p = base
    for part in rel.parts:
        if part.rstrip(" .") != part or part.lower() == ".git":
            raise ValueError(f"unsafe component {part!r}")
        p = p / part
        if linked(p):
            raise ValueError(f"link or reparse point {p}")
    p.resolve().relative_to(base)
    return p


def repo(root):
    # Limit discovery to this workspace and its real Git parents.
    if not any((p / ".git").exists() for p in [root, *root.parents]):
        return {"branch": "N/A", "head": "N/A"}

    def git(*args, allowed=(0,)):
        res = subprocess.run(["git", "--no-optional-locks", "-C", str(root), *args],
                             capture_output=True, timeout=15)
        if res.returncode not in allowed:
            raise ValueError("cannot read Git " + args[0])
        return res.stdout.decode("utf-8", "replace").strip()

    branch = git("symbolic-ref", "--short", "-q", "HEAD", allowed=(0, 1)) or "HEAD"
    head = git("rev-parse", "--verify", "--quiet", "HEAD", allowed=(0, 1)) or "unborn"
    staged = git("diff", "--cached", "--raw", "--no-ext-diff", "--no-abbrev", "--", ".",
                 ":(exclude,glob).project-memory/**")
    return {"branch": branch, "head": head, "staged_sha256": sha(staged.encode())}


def fingerprint(p, force=False):
    s = p.stat()
    if not stat.S_ISREG(s.st_mode):
        raise ValueError(f"not a regular file {p}")
    if not force and s.st_size > LIMIT:
        return f"meta:{s.st_size}:{s.st_mtime_ns}"
    h = hashlib.sha256()
    with p.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    t = p.stat()
    if (s.st_size, s.st_mtime_ns, s.st_ino) != (t.st_size, t.st_mtime_ns, t.st_ino):
        raise ValueError(f"file changed during read {p}")
    return "sha256:" + h.hexdigest()


def scan(root, config):
    files = {}
    visited = set()

    def visit(p, explicit=False):
        name = p.relative_to(root).as_posix()
        if p in visited:
            return
        if linked(p):
            files[name] = "skipped:link"
        elif p.is_dir():
            if p.name.lower() == MEM:
                return
            if not explicit and p.name.lower() in SKIP:
                files[name] = "skipped:cache"
                return
            visited.add(p)
            files.pop(name, None)
            for child in p.iterdir():
                visit(child)
        elif p.is_file():
            files[name] = fingerprint(p)
            visited.add(p)
        else:
            raise ValueError(f"unavailable or special file {p}")

    for p in root.iterdir():
        visit(p)
    for kind in ("watch", "critical"):
        for name in config[kind]:
            p = safe(root, name)
            if any(part.lower() == MEM for part in p.relative_to(root).parts):
                raise ValueError("memory is monitored separately")
            if not p.exists():
                raise ValueError(f"required path missing {name}")
            if kind == "critical":
                key = p.relative_to(root).as_posix()
                if not files.get(key, "").startswith("sha256:"):
                    files[key] = fingerprint(p, True)
            else:
                visit(p, True)
    return files


def load_json(path):
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("version") != 2 or
            any(not isinstance(data.get(k), dict) for k in ("git", "files", "docs", "config")) or
            any(not isinstance(data["config"].get(k), list) or
                any(not isinstance(v, str) for v in data["config"][k]) for k in ("critical", "watch"))):
        raise ValueError("invalid baseline schema")
    return data


def atomic(path, content, previous=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(content)
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            tmp.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        # Windows denies replace while a reader has the destination open.
        # Retry only transient sharing failures, rechecking the previous bytes.
        for attempt in range(6):
            if (path.read_bytes() if path.exists() else None) != previous:
                raise ValueError(f"external edit during save {path}")
            try:
                os.replace(temp, path)
                break
            except PermissionError:
                if os.name != "nt" or attempt == 5:
                    raise
                time.sleep(0.015 * (2 ** attempt))
    finally:
        temp.unlink(missing_ok=True)


def audit(mem, latest):
    alerts = 0
    for name in [*CORE, latest]:
        p = safe(mem, name)
        if not p.exists():
            if name in ("MEMORY.md", "PITFALLS.md", latest, "handoffs/INDEX.md"):
                print("MISSING", name)
                alerts += 1
            continue
        lines = p.read_text(encoding="utf-8-sig").splitlines()
        limit = {"MEMORY.md": 120, latest: 100}.get(name)
        if limit and len(lines) > limit:
            print("OVER_BUDGET", name, len(lines))
            alerts += 1
        if name == "PITFALLS.md" and sum(s.startswith("**[") for s in lines) >= 30:
            print("SPLIT_PITFALLS")
            alerts += 1
        for i, line in enumerate(lines, 1):
            if re.search(r"\[(?:临时假设|未核实|待验证|未验证)", line):
                if alerts < 20:
                    print(f"REVIEW {name}:{i}")
                alerts += 1
    folder = safe(mem, "handoffs")
    briefs = [p for p in folder.glob("*.md") if not p.name.startswith(("LATEST", "INDEX"))]
    if len(briefs) >= 10:
        print("CONSOLIDATE", len(briefs))
        alerts += 1
    print(f"AUDIT active={len(briefs)} alerts={alerts}")
    return 1 if alerts else 0


def prepare(mem, latest, puts):
    changes = {}
    for item in puts:
        key, sep, src = item.partition("=")
        if key == "LATEST":
            key = latest
        new_brief = re.fullmatch(r"handoffs/\d{8}_\d{4,6}_[\w-]+\.md", key)
        if not sep or key in changes or (key not in CORE + [latest] and not new_brief):
            raise ValueError(f"unsupported or duplicate target {key}")
        dst = safe(mem, key)
        if new_brief and dst.exists():
            raise ValueError("archive already exists")
        data = Path(src).read_bytes()
        if not data.decode("utf-8-sig").strip():
            raise ValueError(f"empty draft {key}")
        if key == "handoffs/INDEX.md" and dst.exists() and not data.startswith(dst.read_bytes()):
            raise ValueError("index is append-only; preserve original bytes")
        changes[key] = data
    return changes


def commit(mem, state, changes, baseline, revision, expected, root, git):
    mem.mkdir(exist_ok=True)
    lock = safe(mem, ".save.lock")
    try:
        handle = lock.open("x")
    except FileExistsError:
        print("STATUS: BUSY")
        return 4
    try:
        with handle:
            handle.write(str(os.getpid()))
        if revision() != expected or repo(root) != git:
            print("STATUS: CONFLICT")
            return 4
        targets = {safe(mem, k): v for k, v in changes.items()}
        if any(dst.name[:1].isdigit() and dst.exists() for dst in targets):
            raise ValueError("archive already exists")
        targets[state] = encode(baseline) + b"\n"
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = safe(mem, "backups/" + stamp)
        prior = {}
        for dst in targets:
            prior[dst] = dst.read_bytes() if dst.exists() else None
            if prior[dst] is not None:
                atomic(backup / dst.relative_to(mem), prior[dst])
        if revision() != expected:
            print("STATUS: CONFLICT")
            return 4
        # Cooperating writers share the lock. Publish the baseline last.
        for dst, data in targets.items():
            atomic(dst, data, prior[dst])
        print("STATUS: SAVED", state.relative_to(root))
        if backup.exists():
            print("BACKUP", backup.relative_to(root))
        return 0
    finally:
        lock.unlink(missing_ok=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["token", "snapshot", "check", "save", "audit"])
    cli.add_argument("--root", type=Path, default=Path.cwd())
    cli.add_argument("--lane", help="explicit branch suffix, or '-' for shared LATEST")
    cli.add_argument("--watch", action="append", help="required path(s), comma separated")
    cli.add_argument("--critical", action="append", help="file to always SHA-256, repeatable")
    cli.add_argument("--expect", help="memory revision from token/check")
    cli.add_argument("--put", action="append", default=[], help="LATEST=external.md or NAME.md=external.md")
    cli.add_argument("--reset-scope", action="store_true", help="clear stored watch/critical before adding")
    args = cli.parse_args()
    if args.action != "save" and (args.put or args.expect or args.reset_scope):
        cli.error("write options require save")
    if args.action == "save" and not args.expect:
        cli.error("save requires --expect")
    root = args.root.resolve(strict=True)
    if not root.is_dir():
        cli.error("root must be a project directory")
    mem = safe(root, MEM)
    git = repo(root)
    lane = args.lane
    if lane is None:
        branch = git["branch"]
        slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", branch).strip("_") or "detached"
        lane = slug if branch not in ("HEAD", "main", "master", "N/A") and safe(
            mem, f"handoffs/LATEST.{slug}.md").exists() else "-"
    if not re.fullmatch(r"[a-zA-Z0-9._-]{1,160}", lane):
        cli.error("invalid lane")
    suffix = "" if lane == "-" else "." + lane
    latest = f"handoffs/LATEST{suffix}.md"
    state = safe(mem, f"state{suffix}.json")

    def docs():
        result = {}
        for key in CORE + [latest]:
            p = safe(mem, key)
            if p.exists():
                result[key] = fingerprint(p, True)
        return result

    def revision():
        return sha(encode([str(root), latest, git, docs(),
                           fingerprint(state, True) if state.exists() else None]))

    if safe(mem, ".save.lock").exists():
        print("STATUS: BUSY")
        return 4
    if args.action == "audit":
        return audit(mem, latest)
    rev = revision()
    if args.action == "token":
        print(rev)
        return 0
    if args.action == "save" and args.expect != rev:
        print("STATUS: CONFLICT")
        return 4
    old = load_json(state)
    if args.action == "check" and old is None:
        print("STATUS: NO_BASELINE", latest, "TOKEN", rev)
        return 2
    config = {"watch": [], "critical": []}
    if old and not args.reset_scope:
        config = {key: list(old["config"][key]) for key in config}
    for key in config:
        for arg in getattr(args, key) or []:
            for path in (arg.split(",") if key == "watch" else [arg]):
                if path not in config[key]:
                    config[key].append(path)
    current = {"version": 2, "git": git, "config": config, "docs": docs(), "files": scan(root, config)}
    if revision() != rev or repo(root) != git or safe(mem, ".save.lock").exists():
        print("STATUS: BUSY_OR_CHANGED")
        return 4
    if args.action == "snapshot":
        print(encode(current).decode("utf-8"))
        return 0
    if args.action == "save":
        changes = prepare(mem, latest, args.put)
        for key, data in changes.items():
            if key in CORE + [latest]:
                current["docs"][key] = "sha256:" + sha(data)
        if latest not in current["docs"]:
            raise ValueError("missing LATEST, supply --put LATEST=path")
        return commit(mem, state, changes, current, revision, rev, root, git)
    print("LATEST", latest, "TOKEN", rev)
    modes = [v.partition(":")[0] for v in current["files"].values()]
    print("COVERAGE", *(f"{m}={modes.count(m)}" for m in ("sha256", "meta", "skipped")))
    count = 0
    for group in ["docs", "git", "config", "files"]:
        before, now = old[group], current[group]
        for key in sorted(before.keys() | now.keys()):
            if before.get(key) != now.get(key):
                if count < 25:
                    action = "added" if key not in before else "removed" if key not in now else "changed"
                    print(action, group, json.dumps(key, ensure_ascii=False))
                count += 1
    if latest not in current["docs"] and latest not in old["docs"]:
        raise ValueError("invalid baseline without LATEST")
    print(f"STATUS: DRIFT total={count}" if count else "STATUS: CLEAN")
    return 1 if count else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError, RuntimeError, TypeError) as error:
        print("STATUS: UNVERIFIED", str(error), file=sys.stderr)
        sys.exit(3)

