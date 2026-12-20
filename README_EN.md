[![CI](https://github.com/Perbo-qaq/project-memory-handoff/actions/workflows/ci.yml/badge.svg)](https://github.com/Perbo-qaq/project-memory-handoff/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[中文](README.md) | English

# Project Memory Handoff

A Codex skill for resuming research and engineering work across sessions. Markdown records keep decisions, pitfalls, open tasks and evidence together. A separate snapshot helps detect changes in Git repositories and ordinary folders.

## Install

Use Python 3.9+ from the repository root. The skill uses the standard library. Git projects also require Git.

```sh
python install.py --dry-run
python install.py
python install.py --upgrade
```

Use the second command for a first install. Upgrade backs up the previous copy under `.skill-backups` beside the skills directory. The default destination is `$CODEX_HOME/skills` or `$HOME/.codex/skills`. Override it with `--target DIR`.

## Use

Invoke `$project-memory-handoff` in Codex and specify the actual project directory. Ask to initialize memory, save progress, write a handoff, resume, or audit records. Optional RUNS.md and EVIDENCE.md templates connect results to their sources. Keep project records private.

## Checks and recovery

- Files up to 8 MiB are hashed. Larger files use size and modification time unless selected by `--critical` or `--critical-glob "cases/**/config.json"`. Caches, links and historical backups are outside normal coverage.
- Save scans drafts for possible credentials and local paths. Warnings do not redact content. Pass `--strict` to block a flagged save. Inspect drafts manually before sharing.
- Each save stages its files and records a pending transaction before replacing individual files. Other readers can see partial updates. If a check reports COMMIT_PENDING, verify that the writer has stopped and review the backup before running the printed rollback command. Rollback refuses conflicting edits.
- PID and Slurm queries run only on request. Remote queries require trusted SSH access. Scheduler status does not establish numerical validity.

## Test

```sh
python -I -B -X utf8 tests/test_v2.py
```

The 19 tests use temporary projects and simulated Slurm responses. See the [changelog](CHANGELOG.md) and [MIT license](LICENSE).
