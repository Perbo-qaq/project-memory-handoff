# Project Memory Handoff

**Resume a Codex project in a new conversation.** A handoff records the project background, plan, results and technical decisions in local Markdown files. When you resume, Codex checks what changed and finds the evidence behind earlier work.

Ask “Have we already tested this?” to trace a result back to its report, check which version and conditions it covered, and decide what still needs testing. Works with Git repositories and ordinary folders.

[![CI](https://github.com/Perbo-qaq/project-memory-handoff/actions/workflows/ci.yml/badge.svg)](https://github.com/Perbo-qaq/project-memory-handoff/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[中文](README.md) | English

## Install

Use Python 3.9+ from the repository root. The skill uses the standard library. Git projects also require Git.

```sh
python install.py --dry-run
python install.py
python install.py --upgrade
```

Use the second command for a first install. Upgrade backs up the previous copy under `.skill-backups` beside the skills directory. The default destination is `$CODEX_HOME/skills` or `$HOME/.codex/skills`. Override it with `--target DIR`.

## Use

Invoke `$project-memory-handoff` in Codex and specify the actual project directory. Ask to initialize memory, save progress, write a handoff, resume, or audit records. Ask Codex to organize existing records into BACKGROUND.md, PLAN.md, EVIDENCE.md and DECISIONS.md. MEMORY.md indexes the project, handoffs/LATEST.md records recent progress, and RUNS.md optionally tracks experiments. Keep project records private.

## Serial handoffs across agents

Ask Codex to run implementation, review and delivery in order. Each agent claims one step, checks the previous work, and passes a result, evidence and next action to its successor. A blocked step stays with its owner until explicitly resumed. Publishing a handoff updates the queue, brief, archive, index and baseline in one recoverable transaction.

All participants must share a working directory and use a relay-aware version. This opt-in workflow does not launch agents or prevent direct edits. See the [CLI walkthrough](skills/project-memory-handoff/references/relay.md).

## Checks and recovery

- Files up to 8 MiB are hashed. Larger files use size and modification time unless selected by `--critical` or `--critical-glob "cases/**/config.json"`. Caches, links and historical backups are outside normal coverage.
- Save scans drafts for possible credentials and local paths. Warnings do not redact content. Pass `--strict` to block a flagged save. Inspect drafts manually before sharing.
- Each save stages its files and records a pending transaction before replacing individual files. Other readers can see partial updates. If a check reports COMMIT_PENDING, verify that the writer has stopped and review the backup before running the printed rollback command. Rollback refuses conflicting edits.
- PID and Slurm queries run only on request. Remote queries require trusted SSH access. Scheduler status does not establish numerical validity.

## Test

```sh
python -I -B -X utf8 -m unittest discover -s tests
```

The 19 tests use temporary projects and simulated Slurm responses. See the [changelog](CHANGELOG.md) and [MIT license](LICENSE).
