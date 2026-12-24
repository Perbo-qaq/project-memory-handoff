"""Project memory v2. Python 3.9+. Only 'save' or 'rollback' modifies the project."""
import argparse
import fnmatch
from contextlib import contextmanager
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
SECTIONS = {"background": "BACKGROUND.md", "plan": "PLAN.md",
            "results": "EVIDENCE.md", "decisions": "DECISIONS.md"}
CORE = ["MEMORY.md", *SECTIONS.values(), "PITFALLS.md", "RUNS.md", "handoffs/INDEX.md"]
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


def glob_match(name, pattern):
    # ** consumes zero or more complete components. Ordinary * stops at /.
    parts = pattern.split("/")
    if len(parts) == 1:
        return fnmatch.fnmatchcase(name.split("/")[-1], pattern)
    positions = {0}
    path = name.split("/")
    for part in parts:
        if not positions:
            return False
        if part == "**":
            positions = set(range(min(positions), len(path) + 1))
        else:
            positions = {i+1 for i in positions if i < len(path) and fnmatch.fnmatchcase(path[i], part)}
    return len(path) in positions


SECRET_PATTERNS = {
    "API_KEY": r"\bsk-[A-Za-z0-9_-]{8,}",
    "GITHUB": r"\b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{8,}",
    "AWS": r"\bAKIA[A-Z0-9]{16}\b",
    "PRIVATE_KEY": r"BEGIN (?:[A-Z0-9-]+ )*PRIVATE KEY",
}
PATH_PATTERNS = {
    "LOCAL_PATH": r"(?<![\w:/])(?:[A-Za-z]:[\\/]|\\\\[^\\\s]+\\|/(?:Users|home|root|var|tmp|etc|mnt|opt|srv|data|Volumes|private|usr|workspace)/)",
}


def inspect_drafts(changes, allow_paths=False):
    secret_hits = 0
    path_hits = 0
    shown = 0
    for name, data in changes.items():
        for number, line in enumerate(data.decode("utf-8-sig").splitlines(), 1):
            for kind, pattern in SECRET_PATTERNS.items():
                if re.search(pattern, line):
                    if shown < 20:
                        print(f"WARNING {kind} {name}:{number}", file=sys.stderr)
                        shown += 1
                    secret_hits += 1
            if not allow_paths:
                for kind, pattern in PATH_PATTERNS.items():
                    if re.search(pattern, line):
                        if shown < 20:
                            print(f"WARNING {kind} {name}:{number}", file=sys.stderr)
                            shown += 1
                        path_hits += 1
    return secret_hits, path_hits


def generate_drafts(root, out_dir, latest, rev, git, mode="init", topic="handoff", research=False):
    out = out_dir.resolve()
    try:
        out.relative_to(root)
    except ValueError:
        pass
    else:
        raise ValueError("draft output directory must be outside project root")

    skill_dir = Path(__file__).resolve().parents[1]
    tmpl_dir = skill_dir / "templates"
    out.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_topic = re.sub(r"[^\w-]+", "_", topic).strip("_") or "handoff"

    # Existing long-term files are the source for edits. Never regenerate over them.
    keys = [] if mode == "structure" else ["LATEST"]
    if mode in ("init", "structure"):
        keys.extend(["MEMORY.md", *SECTIONS.values()])
        if mode == "init":
            keys.extend(["PITFALLS.md", "handoffs/INDEX.md"])
        if research:
            keys.append("RUNS.md")
    mem = safe(root, MEM)
    if mode == "structure" and not safe(mem, latest).is_file():
        raise ValueError("structure needs an existing LATEST; use init for a new project")
    written = []
    puts = []
    for put_key in keys:
        name = Path(put_key).stem
        tmpl = tmpl_dir / (("HANDOFF" if put_key == "LATEST" else name) + ".template.md")
        target = out / (name.lower() + ".md")
        existing = safe(mem, latest if put_key == "LATEST" else put_key)
        if existing.is_file() and mode != "handoff":
            data = existing.read_bytes()
        else:
            data = tmpl.read_bytes()
        with target.open("xb") as stream:
            stream.write(data)
        written.append(str(target))
        puts.append(f'--put "{put_key}={target}"')

    if mode == "handoff":
        archive_rel = f"handoffs/{stamp}_{safe_topic}.md"
        puts.append(f'--put "{archive_rel}={out / "latest.md"}"')

        index = safe(mem, "handoffs/INDEX.md")
        index_draft = out / "index.md"
        with index_draft.open("xb") as stream:
            stream.write(index.read_bytes() if index.is_file() else (tmpl_dir / "INDEX.template.md").read_bytes())
        written.append(str(index_draft))
        print("APPEND_INDEX_ROW", archive_rel, "to", index_draft)
        puts.append(f'--put "handoffs/INDEX.md={index_draft}"')

    print(f"DRAFT_DIR {out}")
    print(f"TOKEN {rev}")
    print(f"LATEST {latest}")
    for path in written:
        print(f"WROTE {path}")
    if latest != "handoffs/LATEST.md":
        branch_opt = " --lane " + latest[len("handoffs/LATEST."):-3]
    else:
        branch_opt = " --lane -"
    print(f'NEXT python -I -X utf8 "{Path(__file__).resolve()}" save --root "{root}"{branch_opt} --strict --expect {rev} ' + " ".join(puts))
    return 0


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
            files[name] = fingerprint(p, any(glob_match(name, pat) for pat in config["critical_globs"]))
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
    patterns = data["config"].setdefault("critical_globs", [])
    if not isinstance(patterns, list) or not all(isinstance(v, str) for v in patterns):
        raise ValueError("invalid critical_globs")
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
    structured = any(safe(mem, name).exists() for name in SECTIONS.values() if name != "EVIDENCE.md")
    for name in [*CORE, latest]:
        p = safe(mem, name)
        if not p.exists():
            if name in ("MEMORY.md", "PITFALLS.md", latest, "handoffs/INDEX.md") or (
                    structured and name in SECTIONS.values()):
                print("MISSING", name)
                alerts += 1
            continue
        lines = p.read_text(encoding="utf-8-sig").splitlines()
        template = Path(__file__).resolve().parents[1] / "templates" / (p.stem + ".template.md")
        if name in SECTIONS.values() and (
                not any(line.strip() and not line.startswith("#") for line in lines) or
                (template.is_file() and lines == template.read_text(encoding="utf-8-sig").splitlines())):
            print("EMPTY", name)
            alerts += 1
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


@contextmanager
def writer(mem):
    # Kernel releases this lock even on an abrupt process exit.
    mem.mkdir(exist_ok=True)
    with safe(mem, ".writer").open("a+b") as gate:
        gate.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(gate.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(gate.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        flag = safe(mem, ".save.lock")
        flag.write_text(str(os.getpid()), encoding="ascii")
        try:
            yield True
        finally:
            flag.unlink(missing_ok=True)


def recover(mem, marker):
    with writer(mem) as acquired:
        if not acquired:
            print("STATUS: BUSY")
            return 4
        if not marker.exists():
            print("STATUS: NO_PENDING_TRANSACTION")
            return 2
        record = json.loads(marker.read_text(encoding="utf8"))
        stamp = record["stamp"]
        if not re.fullmatch(r"\d{8}T\d{12}Z", stamp):
            raise ValueError("invalid transaction id")
        restore = []
        for name, hashes in record["targets"].items():
            if name not in CORE and not re.fullmatch(
                    r"state(?:\.[\w.-]+)?\.json|handoffs/(?:LATEST(?:\.[\w.-]+)?|\d{8}_\d{4,6}_[\w-]+)\.md", name):
                raise ValueError("invalid recovery target")
            dst = safe(mem, name)
            before, after = hashes
            current = dst.read_bytes() if dst.exists() else None
            digest = sha(current) if current is not None else None
            if digest == before:
                continue
            if digest != after:
                raise ValueError(f"external edit, rollback refused {name}")
            original = None
            if before is not None:
                original = safe(mem, f"backups/{stamp}/{name}").read_bytes()
                if sha(original) != before:
                    raise ValueError(f"damaged backup {name}")
            restore.append((dst, current, original))
        for dst, current, original in restore:
            if original is None:
                if dst.read_bytes() != current:
                    raise ValueError("concurrent edit")
                dst.unlink()
            else:
                atomic(dst, original, current)
        marker.unlink()
        print("STATUS: ROLLED_BACK", stamp)
        return 0


def commit(mem, state, changes, baseline, revision, expected, root, git):
    with writer(mem) as acquired:
        marker = safe(mem, "COMMIT_PENDING")
        if not acquired or marker.exists():
            print("STATUS: BUSY")
            return 4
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
        manifest = {dst.relative_to(mem).as_posix():
                    [sha(prior[dst]) if prior[dst] is not None else None, sha(data)]
                    for dst, data in targets.items()}
        with tempfile.TemporaryDirectory(prefix=".stage-", dir=mem) as temp:
            stage = Path(temp)
            for dst, data in targets.items():
                atomic(stage / dst.relative_to(mem), data)
            atomic(marker, encode({"stamp": stamp, "targets": manifest}))
            for dst in targets:
                data = (stage / dst.relative_to(mem)).read_bytes()
                if data != targets[dst]:
                    raise ValueError("damaged staged file")
                atomic(dst, data, prior[dst])
            marker.unlink()
        print("STATUS: SAVED", state.relative_to(root))
        if backup.exists():
            print("BACKUP", backup.relative_to(root))
        return 0


# Read-only lookup. Never use a stored path to open project artifacts.
def recall(root, mem, latest, query, state, section=None):
    terms = set(query.casefold().split())
    if not terms:
        raise ValueError("empty recall query")
    groups = [
        ("网格无关性 网格独立性 网格敏感性 grid-independence mesh-independence gci"),
        ("时间步无关性 时间步长无关性 时间步独立性 时间步敏感性 timestep-independence"),
    ]
    if terms.intersection({"无关性", "独立性", "irrelevance"}):
        terms.update(["无关性", "独立性", "irrelevance", "网格/时间步"])
    for group in groups:
        if terms.intersection(group.split()):
            terms.update(group.split() + ["irrelevance", "网格/时间步"])
    if "无关性" in terms or "独立性" in terms:
        terms.update(" ".join(groups).split())

    def matches(line):
        folded = line.casefold()
        return any(term in folded for term in terms)

    hits = 0
    skipped = 0
    def scan(key, limit):
        nonlocal hits, skipped
        try:
            path = safe(root, key)
            if not path.is_file():
                return
            if path.stat().st_size > LIMIT:
                skipped += 1
                return
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        except (OSError, ValueError):
            skipped += 1
            return
        found = 0
        for n, line in enumerate(lines, 1):
            if matches(line):
                if found < limit:
                    print(json.dumps([key, n, line[:360]], ensure_ascii=False))
                found += 1
                hits += 1
        if limit and found > limit:
            print("MORE", key, found - limit)

    if section:
        name = SECTIONS[section]
        scan(MEM + "/" + name, 20)
        print("RECALL", name, "matching_lines", hits, "skipped", skipped,
              "searched this section only; no match does not mean not done")
        return 0
    for doc in ["EVIDENCE.md", "DECISIONS.md", "PLAN.md", "BACKGROUND.md",
                "MEMORY.md", latest, "RUNS.md", "PITFALLS.md", "handoffs/INDEX.md"]:
        scan(MEM + "/" + doc, 8 if doc in SECTIONS.values() else 4)
    for folder, pattern in [(MEM + "/handoffs", "[0-9]*.md"), ("02_handoff_memory", "*.md"), (".", "项目交接记忆*.md")]:
        base = root if folder == "." else safe(root, folder)
        if not base.is_dir():
            continue
        shown = 0
        for p in sorted(base.glob(pattern), reverse=True):
            before = hits
            scan(p.relative_to(root).as_posix(), 1 if shown < 3 else 0)
            shown += int(hits > before)
    paths = sorted(k for k in state.get("files", {}) if k.lower().endswith((".md", ".pdf", ".html"))
                   and not any(part in {"site-packages", "node_modules"} or part.startswith(".") for part in Path(k).parts) and matches(k) and not k.startswith(("02_handoff_memory/", MEM + "/")))
    paths.sort(key=lambda k: ("archive" in k.casefold() or "归档" in k, len(Path(k).parts), k))
    for key in paths[:12]:
        print("BASELINE_PATH", json.dumps(key, ensure_ascii=False))
    print("RECALL", "matching_lines", hits, "baseline_paths", len(paths), "skipped", skipped,
          "unverified candidates only; no match does not mean not done")
    return 0





def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["recall", "token", "snapshot", "check", "save", "audit", "rollback", "draft"])
    cli.add_argument("--root", type=Path, default=Path.cwd())
    cli.add_argument("--lane", help="explicit branch suffix, or '-' for shared LATEST")
    cli.add_argument("--watch", action="append", help="required path(s), comma separated")
    cli.add_argument("--critical", action="append", help="file to always SHA-256, repeatable")
    cli.add_argument("--expect", help="memory revision from token/check")
    cli.add_argument("--put", action="append", default=[], help="LATEST=external.md or NAME.md=external.md")
    cli.add_argument("--reset-scope", action="store_true", help="clear stored watch/critical before adding")
    cli.add_argument("--critical-glob", dest="critical_globs", action="append")
    cli.add_argument("--strict", action="store_true")
    cli.add_argument("--allow-paths", action="store_true", help="do not warn/block on local paths during save")
    cli.add_argument("--out", type=Path, help="external draft output directory (required for draft)")
    cli.add_argument("--mode", choices=["init", "handoff", "structure"], default="init")
    cli.add_argument("--topic", default="handoff")
    cli.add_argument("--research", action="store_true", help="also draft RUNS.md in init or structure")
    cli.add_argument("--query", help="recall only, space-separated alternatives")
    cli.add_argument("--section", choices=sorted(SECTIONS), help="limit recall to one long-term file")
    args = cli.parse_args()
    if args.section and args.action != "recall":
        cli.error("--section requires recall")
    if (args.action == "recall") != (args.query is not None):
        cli.error("recall requires --query and only recall accepts it")
    if args.action != "save" and (args.put or args.expect or args.reset_scope or args.strict or args.allow_paths):
        cli.error("write options require save")
    if args.action == "save" and not args.expect:
        cli.error("save requires --expect")
    if args.action == "draft" and not args.out:
        cli.error("draft requires --out")
    root = args.root.resolve(strict=True)
    if not root.is_dir():
        cli.error("root must be a project directory")
    mem = safe(root, MEM)
    marker = safe(mem, "COMMIT_PENDING")
    if args.action == "rollback":
        return recover(mem, marker)
    if marker.exists():
        print("STATUS: COMMIT_PENDING 上次保存可能中断。确认写入已停止后可回滚。")
        print(f'python -I -X utf8 "{Path(__file__).resolve()}" rollback --root "{root}"')
        return 4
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
        print("STATUS: BUSY (if interrupted before staging, run rollback to clear stale flag)")
        return 4
    if args.action == "recall":
        return recall(root, mem, latest, args.query, load_json(state) or {}, args.section)
    if args.action == "audit":
        return audit(mem, latest)
    rev = revision()
    if args.action == "draft":
        return generate_drafts(root, args.out, latest, rev, git, mode=args.mode, topic=args.topic, research=args.research)
    if args.action == "token":
        print(rev)
        return 0
    if args.action == "save" and args.expect != rev:
        print("STATUS: CONFLICT")
        return 4
    old = load_json(state)
    if args.action == "check":
        print("LONG_TERM", *[name + ("=present" if safe(mem, name).is_file() else "=absent")
                              for name in SECTIONS.values()])
        evidence = safe(mem, "EVIDENCE.md")
        print("EVIDENCE", "read EVIDENCE.md" if evidence.is_file() else "no index; search archives",
              "before gap assessment use recall --root <project> --query <topic>")
    if args.action == "check" and old is None:
        print("STATUS: NO_BASELINE", latest, "TOKEN", rev)
        return 2
    config = {"watch": [], "critical": [], "critical_globs": []}
    if old and not args.reset_scope:
        config = {key: list(old["config"][key]) for key in config}
    for key in config:
        for arg in getattr(args, key) or []:
            for path in (arg.split(",") if key == "watch" else [arg]):
                target = key
                if key == "critical" and any(c in path for c in "*?["):
                    target = "critical_globs"
                if target == "critical_globs":
                    path = path.replace("\\", "/")
                    if not path or path.startswith("/") or ":" in path or ".." in path.split("/"):
                        raise ValueError("invalid glob")
                if path not in config[target]:
                    config[target].append(path)
    current = {"version": 2, "git": git, "config": config, "docs": docs(), "files": scan(root, config)}
    if revision() != rev or repo(root) != git or marker.exists() or safe(mem, ".save.lock").exists():
        print("STATUS: BUSY_OR_CHANGED")
        return 4
    if args.action == "snapshot":
        print(encode(current).decode("utf-8"))
        return 0
    if args.action == "save":
        changes = prepare(mem, latest, args.put)
        secret_hits, path_hits = inspect_drafts(changes, allow_paths=args.allow_paths)
        if args.strict and (secret_hits > 0 or (not args.allow_paths and path_hits > 0)):
            print(f"STATUS: SENSITIVE_CONTENT secrets={secret_hits} paths={path_hits}")
            return 5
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
    except (OSError, ValueError, subprocess.SubprocessError, RuntimeError, TypeError, KeyError, AttributeError) as error:
        print("STATUS: UNVERIFIED", str(error), file=sys.stderr)
        sys.exit(3)

