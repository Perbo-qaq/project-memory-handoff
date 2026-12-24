"""Self-contained unit tests for project-memory-handoff v2 scripts."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "project-memory-handoff" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from runtime import observe_log  # noqa: E402

VERIFY = SCRIPTS / "verify_state.py"


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-I", "-X", "utf8", str(VERIFY), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


class ProjectMemoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.proj = self.base / "proj"
        self.drafts = self.base / "drafts"
        self.proj.mkdir()
        (self.proj / "input.txt").write_text("alpha\n", encoding="utf-8")

    def test_full_lifecycle_draft_save_check_drift_audit(self):
        # 1. No baseline initially
        r = run_cli("check", "--root", str(self.proj))
        self.assertEqual(r.returncode, 2)
        self.assertIn("NO_BASELINE", r.stdout)

        # 2. Draft inside project must be rejected
        r_bad = run_cli("draft", "--root", str(self.proj), "--out", str(self.proj / "bad_drafts"))
        self.assertEqual(r_bad.returncode, 3)

        # 3. Valid draft outside project
        r_draft = run_cli("draft", "--root", str(self.proj), "--out", str(self.drafts), "--mode", "init", "--research")
        self.assertEqual(r_draft.returncode, 0)
        tok = [line.split()[1] for line in r_draft.stdout.splitlines() if line.startswith("TOKEN ")][0]
        self.assertTrue((self.drafts / "latest.md").is_file())
        self.assertTrue((self.drafts / "runs.md").is_file())

        # 4. Save with --critical-glob
        r_save = run_cli(
            "save",
            "--root",
            str(self.proj),
            "--expect",
            tok,
            "--critical-glob",
            "*.txt",
            "--put",
            f"LATEST={self.drafts / 'latest.md'}",
            "--put",
            f"MEMORY.md={self.drafts / 'memory.md'}",
            "--put",
            f"PITFALLS.md={self.drafts / 'pitfalls.md'}",
            "--put",
            f"handoffs/INDEX.md={self.drafts / 'index.md'}",
        )
        self.assertEqual(r_save.returncode, 0, r_save.stdout + r_save.stderr)
        self.assertIn("SAVED", r_save.stdout)

        # 5. Clean check
        r_clean = run_cli("check", "--root", str(self.proj))
        self.assertEqual(r_clean.returncode, 0, r_clean.stdout)
        self.assertIn("STATUS: CLEAN", r_clean.stdout)

        # 6. Drift detected on file modification
        (self.proj / "input.txt").write_text("beta\n", encoding="utf-8")
        r_drift = run_cli("check", "--root", str(self.proj))
        self.assertEqual(r_drift.returncode, 1)
        self.assertIn("STATUS: DRIFT", r_drift.stdout)

        # 7. Audit returns 0 or 1 cleanly with AUDIT summary
        r_audit = run_cli("audit", "--root", str(self.proj))
        self.assertIn(r_audit.returncode, (0, 1))
        self.assertIn("AUDIT active=0", r_audit.stdout)

    def test_tiered_sensitive_scan_strict_and_allow_paths(self):
        tok = run_cli("token", "--root", str(self.proj)).stdout.strip()
        self.drafts.mkdir()
        path_only = self.drafts / "path_only.md"
        path_only.write_text("# Case\nPath: D:\\cases\\demo.cas.h5\n", encoding="utf-8")
        secret_draft = self.drafts / "secret.md"
        secret_draft.write_text("# Bad\nkey=sk-1234567890abcdef\n", encoding="utf-8")

        # Strict blocks local path by default
        r1 = run_cli("save", "--root", str(self.proj), "--expect", tok, "--strict", "--put", f"LATEST={path_only}")
        self.assertEqual(r1.returncode, 5)

        # Strict + --allow-paths still blocks real secrets
        r2 = run_cli(
            "save", "--root", str(self.proj), "--expect", tok, "--strict", "--allow-paths", "--put", f"LATEST={secret_draft}"
        )
        self.assertEqual(r2.returncode, 5)

        # Strict + --allow-paths allows local path when no real secrets exist
        r3 = run_cli(
            "save", "--root", str(self.proj), "--expect", tok, "--strict", "--allow-paths", "--put", f"LATEST={path_only}"
        )
        self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)

    def test_commit_pending_and_rollback(self):
        tok = run_cli("token", "--root", str(self.proj)).stdout.strip()
        self.drafts.mkdir()
        latest = self.drafts / "latest.md"
        latest.write_text("# Initial\n", encoding="utf-8")
        self.assertEqual(
            run_cli("save", "--root", str(self.proj), "--expect", tok, "--put", f"LATEST={latest}").returncode, 0
        )

        # Simulate interrupted transaction with a new uncommitted file
        mem = self.proj / ".project-memory"
        import hashlib

        new_content = b"# Partial\n"
        new_file = mem / "handoffs" / "20261220_120000_part.md"
        new_file.write_bytes(new_content)
        marker = mem / "COMMIT_PENDING"
        marker.write_text(
            json.dumps(
                {
                    "stamp": "20261220T120000000000Z",
                    "targets": {"handoffs/20261220_120000_part.md": [None, hashlib.sha256(new_content).hexdigest()]},
                }
            ),
            encoding="utf-8",
        )

        # check must return 4 COMMIT_PENDING
        r_chk = run_cli("check", "--root", str(self.proj))
        self.assertEqual(r_chk.returncode, 4)
        self.assertIn("COMMIT_PENDING", r_chk.stdout)

        # rollback must clean up uncommitted new file and clear marker
        r_rb = run_cli("rollback", "--root", str(self.proj))
        self.assertEqual(r_rb.returncode, 0, r_rb.stdout + r_rb.stderr)
        self.assertIn("ROLLED_BACK", r_rb.stdout)
        self.assertFalse(new_file.exists())
        self.assertFalse(marker.exists())

    def test_runtime_observe_log_markers_and_stalled(self):
        log_file = self.base / "solver.log"
        log_file.write_text("iter 1\n", encoding="utf-8")
        self.assertEqual(observe_log(log_file, wait_seconds=0.05)["log_status"], "STALLED")

        (self.base / "CASE_DONE.txt").write_text("ok\n", encoding="utf-8")
        self.assertEqual(observe_log(log_file)["log_status"], "DONE")

        (self.base / "MS_WATCHDOG_ABORT.txt").write_text("trip\n", encoding="utf-8")
        self.assertEqual(observe_log(log_file)["log_status"], "ABORTED")


if __name__ == "__main__":
    unittest.main()
