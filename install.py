#!/usr/bin/env python3
"""Cross-platform installer/upgrader for project-memory-handoff."""
import argparse
import datetime
import os
import shutil
import tempfile
import sys
from pathlib import Path

SKILL_NAME = "project-memory-handoff"


def get_codex_skills_dir() -> Path:
    base = os.environ.get("CODEX_HOME")
    if base:
        return Path(base).expanduser() / "skills"
    return Path.home() / ".codex" / "skills"


def main() -> int:
    parser = argparse.ArgumentParser(description=f"Install or upgrade {SKILL_NAME}.")
    parser.add_argument("--upgrade", action="store_true", help="Backup existing install and replace it.")
    parser.add_argument("--target", type=Path, default=None, help="Custom skills directory.")
    parser.add_argument("--dry-run", action="store_true", help="Print actions without modifying files.")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent
    src = repo_root / "skills" / SKILL_NAME
    if not src.is_dir():
        print(f"[ERROR] Source skill directory not found: {src}", file=sys.stderr)
        return 1

    skills_dir = args.target.expanduser() if args.target else get_codex_skills_dir()
    dst = skills_dir / SKILL_NAME

    if (dst.is_symlink() or dst.resolve() == src or src in dst.resolve().parents
            or dst.resolve() in src.parents or (dst.exists() and not dst.is_dir())):
        parser.error("unsafe target or overlapping source")
    backup = None
    if dst.exists():
        if not args.upgrade:
            print(f"[ABORT] {dst} exists, use --upgrade")
            return 2
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup = skills_dir.parent / ".skill-backups" / f"{SKILL_NAME}-{ts}"
        print(f"[BACKUP] {dst} -> {backup}")
    print(f"[INSTALL] {src} -> {dst}")
    if args.dry_run:
        return 0
    skills_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=skills_dir) as tmp:
        stage = Path(tmp) / "skill"
        shutil.copytree(src, stage, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        if not (stage / "SKILL.md").is_file():
            raise ValueError("missing SKILL.md")
        if backup:
            backup.parent.mkdir(exist_ok=True)
            dst.rename(backup)
        try:
            stage.rename(dst)
        except OSError:
            if backup and not dst.exists():
                backup.rename(dst)
            raise
    print("[DONE]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
