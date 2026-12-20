"""Read-only observations. No stored hosts, shell interpolation or job control."""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys


def run(command):
    proc = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                          timeout=18, encoding="utf-8", errors="replace")
    if proc.returncode:
        raise ValueError(f"{command[0]} exit={proc.returncode}")
    return proc.stdout.strip()


def local(pid):
    if os.name == "nt":
        cmd = (f"$p=Get-Process -Id {pid} -ErrorAction Stop; "
               "$p.Id; $p.ProcessName; $p.StartTime.ToUniversalTime().ToString('o'); $p.CPU")
        output = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd])
        lines = output.splitlines()
        if len(lines) < 3 or lines[0] != pid:
            raise ValueError("process identity unavailable")
        return {"pid": pid, "name": lines[1], "started_utc": lines[2], "cpu_seconds": lines[3:4]}
    output = run(["ps", "-p", pid, "-o", "pid=,lstart=,time=,comm="])
    if not output or output.split()[0] != pid:
        raise ValueError("PID unavailable")
    return {"ps": output}


def slurm(job, host, runner=run):
    ssh = []
    if host:
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,252}", host):
            raise ValueError("use a trusted SSH alias")
        ssh = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
               "-o", "UpdateHostKeys=no", "-o", "ClearAllForwardings=yes",
               "-o", "ForwardAgent=no", "-o", "ConnectTimeout=8", host]
    if not re.fullmatch(r"[1-9][0-9]{0,14}(?:_[0-9]{1,12})?", job):
        raise ValueError("expected numeric JobID or JobID_arrayIndex")
    queue = runner(ssh + ["squeue", "-h", "-j", job, "-o", "%i,%T,%M,%D"]).splitlines()
    rows = [row.split(",") for row in queue if row.split(",")[0] == job]
    if len(rows) == 1 and len(rows[0]) == 4 and rows[0][1]:
        _, status, elapsed, nodes = rows[0]
        return {"source": "squeue", "job": job, "state": status, "elapsed": elapsed, "nodes": nodes}
    if queue:
        raise ValueError("ambiguous queue result, specify one job or array element")
    history = runner(ssh + ["sacct", "-n", "-X", "-P", "-j", job,
                            "-o", "JobID,State,ExitCode,End"]).splitlines()
    rows = [row.split("|") for row in history if row.split("|")[0] == job]
    if len(rows) != 1 or len(rows[0]) < 4 or not rows[0][1]:
        raise ValueError("job not uniquely found in accounting")
    _, status, code, end = rows[0][:4]
    return {"source": "sacct", "job": job, "state": status, "exit": code, "end": end}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--pid")
    group.add_argument("--job")
    cli.add_argument("--host", help="trusted SSH alias for Slurm only")
    args = cli.parse_args()
    if args.pid is not None and (args.host or not re.fullmatch(r"[1-9][0-9]{0,9}", args.pid)):
        cli.error("expected a positive local PID")
    if args.host == "":
        cli.error("empty host")
    data = {"queried_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "host": args.host or "local"}
    try:
        data.update(local(args.pid) if args.pid else slurm(args.job, args.host))
        data["observation"] = "OBSERVED"
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        data.update(observation="UNVERIFIED", reason=str(exc))
    print(json.dumps(data, ensure_ascii=False))
    return 0 if data["observation"] == "OBSERVED" else 3


if __name__ == "__main__":
    sys.exit(main())

