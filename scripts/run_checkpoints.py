#!/usr/bin/env python3
"""Run the P0..P8 milestone checkpoints inside the task container.

Usage (from the host with the dev container running):
    docker exec tessera-dev python3 /app/scripts/run_checkpoints.py

Each checkpoint is a deterministic command.  Before a checkpoint runs, every
dependency listed in checkpoints/checkpoints.json must already have passed.
The runner records start/finish timestamps, wall-clock duration, the wait time
between checkpoints and the token usage (always 0: these are not model runs).
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def main():
    spec = json.loads((REPO / "checkpoints" / "checkpoints.json").read_text(encoding="utf-8"))
    env = dict(os.environ)
    env["PYTHONPATH"] = "/app/solution:/app/tests"
    env["TESSERA_CONFIG"] = "/app/environment/config/recon.json"
    env["TESSERA_SOLUTION"] = "/app/solution"
    env["PYTHONUTF8"] = "1"
    results = []
    status = {}
    deps_ok = True
    prev_end = time.time()
    for cp in spec["checkpoints"]:
        missing = [d for d in cp["dependsOn"] if status.get(d) != "PASS"]
        if missing:
            deps_ok = False
            results.append({"id": cp["id"], "title": cp["title"], "status": "BLOCKED",
                            "missingDependencies": missing})
            status[cp["id"]] = "BLOCKED"
            print("CHECKPOINT %s BLOCKED deps=%s" % (cp["id"], ",".join(missing)), flush=True)
            continue
        wait = round(time.time() - prev_end, 3)
        started_at = time.time()
        t0 = time.monotonic()
        out = ""
        code = None
        timed_out = False
        try:
            proc = subprocess.run(cp["command"], cwd=str(REPO), env=env, capture_output=True,
                                  text=True, timeout=cp["timeoutSeconds"])
            code, out = proc.returncode, proc.stdout + proc.stderr
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            code = 124
            out = (exc.stdout or "") + (exc.stderr or "")
        except Exception as exc:  # command not found etc.
            code = 127
            out = str(exc)
        duration = round(time.monotonic() - t0, 3)
        finished_at = time.time()
        ok = (code == 0) and not timed_out
        status[cp["id"]] = "PASS" if ok else "FAIL"
        tail = "\n".join(out.strip().splitlines()[-4:])
        results.append({"id": cp["id"], "title": cp["title"], "dependsOn": cp["dependsOn"],
                        "command": " ".join(cp["command"]), "status": status[cp["id"]],
                        "exitCode": code, "timedOut": timed_out, "startedAt": iso(started_at),
                        "finishedAt": iso(finished_at), "durationSeconds": duration,
                        "waitBeforeSeconds": wait, "tokenUsage": 0, "outputTail": tail})
        prev_end = finished_at
        print("CHECKPOINT %s %s %.1fs" % (cp["id"], status[cp["id"]], duration), flush=True)
    total = len(results)
    passed = sum(1 for r in results if r["status"] == "PASS")
    verdict = "PASS" if passed == total and deps_ok else "FAIL"
    report = {"kind": "PHASES", "verdict": verdict, "total": total, "passed": passed,
              "depsOk": deps_ok, "generatedAt": iso(time.time()), "checkpoints": results}
    out_path = REPO / "reports" / "checkpoints.json"
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("PHASES %s %d/%d deps=%s" % (verdict, passed, total, "ok" if deps_ok else "broken"))
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
