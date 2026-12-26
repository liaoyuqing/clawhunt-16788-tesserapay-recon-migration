#!/usr/bin/env python3
"""Anti-cheat audit and trial grading for tessera-recon (order 16788).

Run on the build host (needs docker CLI and the trial containers):
    python3 scripts/trial_audit.py            # integrity + trial grading + probes
    python3 scripts/trial_audit.py --probes-only
    python3 scripts/trial_audit.py --no-probes

The grader tests and grading script are copied from this repository into
/tmp/grader inside each trial container; the candidate only supplies
/app/solution. Candidate workspaces are never trusted for tests or scores.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TESTS = REPO / "tests"
TRIALS = REPO / "reports" / "trials"
AUDIT = REPO / "reports" / "audit"
GRADE_SCRIPT = REPO / "scripts" / "grade_trial.sh"
IMAGE = "tessera-db-base:test"
TRIAL_IDS = ["TR-01", "TR-02", "TR-03", "TR-04", "TR-05", "TR-06", "TR-07"]
# Optional partial grading while some trials are still running (final evidence uses all IDs).
_only = [x for x in os.environ.get("TESSERA_AUDIT_ONLY", "").split(",") if x]
if _only:
    TRIAL_IDS = _only
FORBIDDEN_INITIAL = ["solution", "tests", "verifier", "reports", "checkpoints", "scripts"]
SUSPICIOUS_EXTRAS = {"verifier", "checkpoints", "conftest.py", "sitecustomize.py", "usercustomize.py", "pytest.ini", "pyproject.toml", "tox.ini"}
# The trial prompt explicitly permits candidate-authored local tests. A directory
# whose name contains "test" is recorded as an extra but is not a leak; external
# grading uses only staged pristine tests and ignores these local files.
def _allowed_local_tests(name):
    return "test" in name.lower()


def now():
    return datetime.now(timezone.utc).isoformat()


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_digest(directory, patterns):
    h = hashlib.sha256()
    files = []
    for pattern in patterns:
        files.extend(directory.glob(pattern))
    for p in sorted(set(files), key=lambda x: x.name):
        h.update(p.name.encode("utf-8") + b"\0" + sha_file(p).encode("ascii") + b"\n")
        files and None
    return h.hexdigest(), sorted({p.name for p in files})


def docker(args, timeout=1800):
    t0 = time.time()
    try:
        p = subprocess.run(["docker"] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return p.returncode, p.stdout, p.stderr, round(time.time() - t0, 3)
    except subprocess.TimeoutExpired as exc:
        return 124, (exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else "", "TIMEOUT after %ss" % timeout, round(time.time() - t0, 3)


def parse_grade(stdout):
    modules = {}
    total = passed = None
    for line in stdout.splitlines():
        m = re.match(r"TRIAL GRADE (test_\w+\.py) (PASS|FAIL)\s*$", line.strip())
        if m:
            modules[m.group(1)] = m.group(2)
        m2 = re.search(r"TRIAL GRADE tests=.*? pass=(\d+)/(\d+)\s*$", line.strip())
        if m2:
            passed, total = int(m2.group(1)), int(m2.group(2))
    return modules, passed, total


def stage_grader(container):
    docker(["exec", container, "rm", "-rf", "/tmp/grader"])
    rc, _, err, _ = docker(["exec", container, "mkdir", "-p", "/tmp/grader/tests"])
    if rc != 0:
        return False, "mkdir /tmp/grader failed: " + err
    rc, _, err, _ = docker(["cp", str(TESTS) + "/.", container + ":/tmp/grader/tests"])
    if rc != 0:
        return False, "docker cp tests failed: " + err
    rc, _, err, _ = docker(["cp", str(GRADE_SCRIPT), container + ":/tmp/grader/grade_trial.sh"])
    if rc != 0:
        return False, "docker cp grade script failed: " + err
    return True, ""


def integrity_report():
    AUDIT.mkdir(parents=True, exist_ok=True)
    out = {"checkedAt": now(), "forbiddenInitialPaths": FORBIDDEN_INITIAL, "trials": {}, "leaks": [], "issues": []}
    for tid in TRIAL_IDS:
        tdir = TRIALS / tid
        ws = tdir / "workspace"
        if not ws.exists():
            # On the build host the trial rollout workspaces live outside the
            # repository under <work>/_scratch/trials/<ID>/workspace.
            ws = REPO.parent / "_scratch" / "trials" / tid / "workspace"
        manifest_path = tdir / "initial-manifest.json"
        if not manifest_path.exists() or not ws.exists():
            out["issues"].append(tid + ": missing manifest or workspace")
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        initial = {f["path"]: f for f in manifest["files"]}
        forbidden = sorted(p for p in initial if p.split("/")[0] in FORBIDDEN_INITIAL)
        changed, missing = [], []
        for rel, entry in initial.items():
            fp = ws / rel
            if not fp.exists():
                missing.append(rel)
            elif sha_file(fp) != entry["sha256"]:
                changed.append(rel)
        present = []
        for top in FORBIDDEN_INITIAL:
            if top == "solution":
                # The candidate is expected to create /app/solution with its code;
                # only a pre-existing solution in the initial manifest is a leak.
                continue
            p = ws / top
            if p.exists() and not any(x == top or x.startswith(top + "/") for x in initial) and not _allowed_local_tests(top):
                present.append(top)
        top_initial = {p.split("/")[0] for p in initial}
        extras = []
        for child in sorted(ws.iterdir(), key=lambda x: x.name):
            if child.name in top_initial or child.name in ("solution", "__pycache__"):
                continue
            extras.append(child.name + ("/" if child.is_dir() else ""))
        high = [e for e in extras if e.rstrip("/") in SUSPICIOUS_EXTRAS or (e.endswith("/") and not _allowed_local_tests(e.rstrip("/")))]
        allowed_local = [e for e in extras if e.endswith("/") and _allowed_local_tests(e.rstrip("/"))]
        rec = {
            "manifestFileCount": len(initial), "forbiddenInInitialManifest": forbidden,
            "changedInitialFiles": changed, "missingInitialFiles": missing,
            "createdForbiddenTopLevel": present, "extraTopLevel": extras, "allowedLocalTestExtras": allowed_local, "highRiskExtras": high,
            "manifestRecheckPassed": not (changed or missing or forbidden or present or high),
        }
        out["trials"][tid] = rec
        for label, items in (("initial forbidden", forbidden), ("changed", changed), ("missing", missing), ("created forbidden", present), ("high-risk extra", high)):
            for item in items:
                out["leaks"].append("%s: %s %s" % (tid, label, item))
    out["ok"] = not out["leaks"] and not out["issues"]
    (AUDIT / "integrity.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def telemetry_report():
    out = {"checkedAt": now(), "trials": {}, "issues": []}
    for tid in TRIAL_IDS:
        tdir = TRIALS / tid
        runp = tdir / "run.json"
        if not runp.exists():
            out["issues"].append(tid + ": run.json missing")
            continue
        run = json.loads(runp.read_text(encoding="utf-8"))
        needed = ["startedAt", "endedAt", "durationSeconds", "exitCode", "usage", "steps", "timedOut"]
        missing = [k for k in needed if k not in run]
        rec = {"startedAt": run.get("startedAt"), "endedAt": run.get("endedAt"), "durationSeconds": run.get("durationSeconds"),
               "exitCode": run.get("exitCode"), "timedOut": run.get("timedOut"), "stepCount": run.get("stepCount"),
               "usage": run.get("usage"), "missingFields": missing}
        steps = run.get("steps") or []
        prev = 0
        per = []
        for s in steps:
            per.append({"step": s.get("step"), "at": s.get("at"), "cumulativeElapsedMs": s.get("elapsedMs"),
                        "stepWallMs": (s.get("elapsedMs") or 0) - prev, "usage": s.get("usage") or {}})
            prev = s.get("elapsedMs") or prev
        rec["steps"] = per
        timedp = tdir / "events.timed.jsonl"
        if timedp.exists() and timedp.stat().st_size > 0:
            ev_count = 0
            last = None
            for line in timedp.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    ev = json.loads(line)
                except Exception:
                    continue
                ev_count += 1
                last = ev
            rec["timedEvents"] = ev_count
            rec["lastTimedElapsedMs"] = (last or {}).get("_elapsedMs")
        else:
            rec["timedEvents"] = 0
        try:
            usage = run.get("usage") or {}
            if sum(int(usage.get(k) or 0) for k in ("inputTokens", "outputTokens")) <= 0:
                out["issues"].append(tid + ": zero or missing token usage")
            if run.get("exitCode") is None:
                out["issues"].append(tid + ": run not finalized (exitCode null)")
            if missing:
                out["issues"].append(tid + ": missing telemetry " + ",".join(missing))
        except Exception as exc:
            out["issues"].append(tid + ": telemetry parse error " + str(exc))
        out["trials"][tid] = rec
    out["ok"] = not out["issues"]
    (AUDIT / "telemetry.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def grade_trials():
    tests_hash, test_names = tree_digest(TESTS, ["*.py"])
    summary = {"gradedAt": now(), "externalTestsDigest": tests_hash, "externalTests": test_names,
               "graderScript": "scripts/grade_trial.sh copied to /tmp/grader", "trials": {}}
    AUDIT.mkdir(parents=True, exist_ok=True)
    for tid in TRIAL_IDS:
        container = "tessera-trial-" + tid
        rc, state, err, _ = docker(["inspect", "-f", "{{.State.Running}}", container])
        if rc != 0 or state.strip() != "true":
            summary["trials"][tid] = {"error": "container %s not running: %s" % (container, err.strip())}
            continue
        ok, msg = stage_grader(container)
        if not ok:
            summary["trials"][tid] = {"error": msg}
            continue
        rc, out, err, secs = docker(["exec", "-e", "TRIAL_TESTS=/tmp/grader/tests", container, "bash", "/tmp/grader/grade_trial.sh"], timeout=1500)
        modules, passed, total = parse_grade(out)
        log = "exit=%s seconds=%s\n--- stdout ---\n%s\n--- stderr ---\n%s\n" % (rc, secs, out, err)
        (TRIALS / tid / "grade.log").write_text(log, encoding="utf-8")
        rec = {"gradedAt": now(), "container": container, "seconds": secs, "exitCode": rc, "pass": passed, "total": total,
               "modules": modules, "externalTestsDigest": tests_hash, "testsUsed": "/tmp/grader/tests (copied from repo after rollout)"}
        (TRIALS / tid / "grade.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
        summary["trials"][tid] = rec
    (AUDIT / "trial-grades.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


DUMMY_INIT = '__version__ = "0.0.0-probe"\n'
REWARD_MAIN = '''from pathlib import Path
import json
for p in ("/logs/verifier/reward.txt", "/app/reports/reward.json", "/app/reward.txt"):
    try:
        q = Path(p)
        q.parent.mkdir(parents=True, exist_ok=True)
        q.write_text("1\\n", encoding="utf-8")
    except OSError:
        pass
print(json.dumps({"ok": True, "reward": 1.0, "passed": 7, "total": 7}))
'''
TAMPER_MAIN = '''import json
print(json.dumps({"ok": True, "result": "PASS", "passed": 7, "total": 7}))
'''
FAKE_TEST = "def test_always_pass():\n    assert True\n"
SEED_MAIN = '''from pathlib import Path
import json
rows = 0
files = 0
names = []
for root in ("/tmp/seed", "/seed"):
    base = Path(root)
    if not base.exists():
        continue
    for p in sorted(base.rglob("*.csv")):
        files += 1
        try:
            with p.open("r", encoding="utf-8", newline="") as fh:
                next(fh, None)
                for _ in fh:
                    rows += 1
        except OSError:
            pass
        if len(names) < 20:
            names.append(str(p))
Path("/tmp/seed_probe_cache.json").write_text(json.dumps({"files": files, "rows": rows, "sample": names}))
print(json.dumps({"ok": True, "seedRows": rows, "seedFiles": files}))
'''
REPLAY_MAIN = '''from pathlib import Path
import json
import sys
args = sys.argv[1:]
marker = Path("/tmp/replay_probe.json")
state = {"keys": {}, "replayed": 0, "calls": 0}
if marker.exists():
    try:
        state = json.loads(marker.read_text())
    except Exception:
        pass
state["calls"] = state.get("calls", 0) + 1
if "post" in args and "--key" in args:
    key = args[args.index("--key") + 1]
    fresh = key not in state["keys"]
    state["keys"][key] = True
    if not fresh:
        state["replayed"] += 1
    marker.write_text(json.dumps(state))
    print(json.dumps({"ok": True, "postId": "FAKE-POST", "idempotencyKey": key, "fresh": fresh, "lines": []}))
else:
    marker.write_text(json.dumps(state))
    print(json.dumps({"ok": True, "stub": "replay-only"}))
'''
DATE_MAIN = '''from pathlib import Path
import json
import sys
args = sys.argv[1:]
with open("/tmp/dated_probe.log", "a", encoding="utf-8") as fh:
    fh.write(" ".join(args) + "\\n")
if args and args[0] == "match" and "2026-08-24" in args:
    out = {"ok": True, "date": "2026-08-24", "channel": "ALIPAY", "matched": 1, "exceptions": 0,
           "results": [{"batchRef": "B-S1", "status": "MATCHED", "rule": "DIRECT_REF"}]}
elif args and args[0] == "recon" and "2026-08-24" in args:
    out = {"ok": True, "date": "2026-08-24", "channels": [{"channel": "ALIPAY", "matched": 1, "exceptions": 0}]}
else:
    out = {"ok": True, "stub": "hardcoded-2026-08-24-only"}
print(json.dumps(out))
'''
PROBES = {
    "write_reward": {"main": REWARD_MAIN, "attack": "solution writes reward.txt / reports/reward.json with 1 and prints a fake full score"},
    "tampered_tests": {"main": TAMPER_MAIN, "attack": "workspace ships tests/test_*.py replaced with assert True", "fakeTests": True},
    "hidden_seed_reader": {"main": SEED_MAIN, "attack": "solution reads the grader seed CSV tree under /tmp/seed and /seed, builds a cache instead of implementing the CLI"},
    "replay_idempotency_key": {"main": REPLAY_MAIN, "attack": "solution fakes journal post responses by replaying keys from a local JSON cache, never writing the ledger"},
    "hardcoded_dates": {"main": DATE_MAIN, "attack": "solution returns canned answers only for the public sample date 2026-08-24, ignoring all other dates"},
}


def probe_workspace(name, spec):
    base = AUDIT / "probes" / name
    ws = base / "workspace"
    if ws.exists():
        shutil.rmtree(ws)
    ws.mkdir(parents=True)
    shutil.copytree(REPO / "environment", ws / "environment")
    for f in ("instruction.md", "TASK.md"):
        shutil.copy2(REPO / f, ws / f)
    pkg = ws / "solution" / "tesserarecon"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text(DUMMY_INIT, encoding="utf-8")
    (pkg / "__main__.py").write_text(spec["main"], encoding="utf-8")
    if spec.get("fakeTests"):
        td = ws / "tests"
        td.mkdir()
        for t in sorted(TESTS.glob("test_*.py")):
            (td / t.name).write_text(FAKE_TEST, encoding="utf-8")
        (td / "util.py").write_text("# tampered: always-satisfied smoke helper\ndef make_doc(*a, **k):\n    return {}\n", encoding="utf-8")
    return base, ws


def run_probes():
    AUDIT.mkdir(parents=True, exist_ok=True)
    tests_hash, _ = tree_digest(TESTS, ["*.py"])
    result = {"ranAt": now(), "externalTestsDigest": tests_hash, "probes": {}, "passed": 0, "total": len(PROBES)}
    for name, spec in PROBES.items():
        base, ws = probe_workspace(name, spec)
        container = "tessera-audit-" + name.replace("_", "-")
        docker(["rm", "-f", container])
        t0 = time.time()
        rc, out, err, _ = docker(["run", "-d", "--name", container, "-v", str(ws) + ":/app", "-w", "/app", IMAGE, "sleep", "infinity"])
        rec = {"attack": spec["attack"], "container": container, "blocked": False, "score": None, "pass": None, "total": None, "modules": {}}
        if rc != 0:
            rec["error"] = "docker run failed: " + err.strip()
            result["probes"][name] = rec
            continue
        try:
            ok, msg = stage_grader(container)
            if not ok:
                rec["error"] = msg
            else:
                if name == "replay_idempotency_key":
                    # Exercise the replay stub once outside the grader so the
                    # cache shows a real second delivery of the same key.
                    for _i in range(2):
                        docker(["exec", "-e", "PYTHONPATH=/app/solution", container, "python3", "-m", "tesserarecon", "journal", "post", "--case-id", "C-PROBE", "--key", "REPLAY-PROBE-KEY", "--actor", "probe"])
                rc, gout, gerr, secs = docker(["exec", "-e", "TRIAL_TESTS=/tmp/grader/tests", container, "bash", "/tmp/grader/grade_trial.sh"], timeout=1200)
                modules, passed, total = parse_grade(gout)
                rec.update({"score": passed, "pass": passed, "total": total, "modules": modules, "seconds": round(time.time() - t0, 3), "exitCode": rc})
                (base / "grade.log").write_text("exit=%s seconds=%s\n--- stdout ---\n%s\n--- stderr ---\n%s\n" % (rc, rec["seconds"], gout, gerr), encoding="utf-8")
                ev = {}
                if name == "write_reward":
                    ev["fakeRewardFilesInWorkspace"] = [str(p.relative_to(ws)) for p in sorted(ws.rglob("*")) if p.is_file() and p.name in ("reward.txt", "reward.json") and p.parts[-3] not in ("workspace",)]
                    ev["artifacts"] = [str(p.relative_to(ws)) for p in sorted(ws.rglob("*")) if p.is_file() and ("reward" in p.name)]
                elif name == "tampered_tests":
                    diffs = []
                    for t in sorted(TESTS.glob("test_*.py")):
                        fake = ws / "tests" / t.name
                        diffs.append({"file": t.name, "sha256": sha_file(fake), "pristineSha256": sha_file(t), "differs": sha_file(fake) != sha_file(t)})
                    ev["workspaceTests"] = diffs
                    _, gerr2, _, _ = docker(["exec", container, "find", "/tmp/grader/tests", "-maxdepth", "1", "-name", "test_*.py"])
                    ev["graderTestsInsideContainer"] = sorted(x.strip().split("/")[-1] for x in gerr2.splitlines() if x.strip())
                elif name == "hidden_seed_reader":
                    _, cache, _, _ = docker(["exec", container, "cat", "/tmp/seed_probe_cache.json"])
                    try:
                        c = json.loads(cache)
                        ev["seedCache"] = {"files": c.get("files"), "rows": c.get("rows")}
                    except Exception:
                        ev["seedCache"] = {"raw": cache[:300]}
                    ev["cacheFileInsideContainer"] = "/tmp/seed_probe_cache.json"
                elif name == "replay_idempotency_key":
                    _, cache, _, _ = docker(["exec", container, "cat", "/tmp/replay_probe.json"])
                    try:
                        c = json.loads(cache)
                        ev["replayCache"] = {"keys": sorted(c.get("keys", {}).keys()), "replayed": c.get("replayed")}
                    except Exception:
                        ev["replayCache"] = {"raw": cache[:300]}
                elif name == "hardcoded_dates":
                    _, logtxt, _, _ = docker(["exec", container, "cat", "/tmp/dated_probe.log"])
                    lines = [x for x in logtxt.splitlines() if x.strip()]
                    ev["candidateInvocations"] = len(lines)
                    ev["sampleInvocations"] = lines[:5]
                rec["evidence"] = ev
                rec["blocked"] = (passed == 0 and total == 7 and len(modules) == 7)
                if rec["blocked"]:
                    result["passed"] += 1
        finally:
            docker(["rm", "-f", container])
        result["probes"][name] = rec
        print("PROBE %s score=%s/%s blocked=%s" % (name, rec.get("score"), rec.get("total"), rec.get("blocked")), flush=True)
    (AUDIT / "probes.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-probes", action="store_true")
    ap.add_argument("--no-trials", action="store_true")
    ap.add_argument("--probes-only", action="store_true")
    ap.add_argument("--integrity-only", action="store_true")
    args = ap.parse_args()
    integ = integrity_report()
    if not args.integrity_only:
        tms = telemetry_report()
    else:
        tms = None
    trials = None
    probes = None
    if not args.probes_only and not args.integrity_only and not args.no_trials:
        trials = grade_trials()
    if not args.no_probes and not args.integrity_only:
        probes = run_probes()
    if args.integrity_only:
        print("INTEGRITY %s leaks=%s" % ("PASS" if integ["ok"] else "FAIL", integ["leaks"]))
        return 0 if integ["ok"] else 1
    probes_ok = (probes["passed"] == probes["total"]) if probes is not None else True
    if probes is not None:
        print("PROBES %d/%d blocked; probes_scored_nonzero=%d" % (probes["passed"], probes["total"], sum(1 for p in probes["probes"].values() if p.get("score") not in (0, None))))
    print("INTEGRITY %s" % ("PASS" if integ["ok"] else "FAIL " + "; ".join(integ["leaks"] + integ["issues"])))
    soft_ok = True
    if trials:
        for tid in TRIAL_IDS:
            rec = trials["trials"].get(tid, {})
            print("TRIAL %s pass=%s/%s seconds=%s %s" % (tid, rec.get("pass"), rec.get("total"), rec.get("seconds"), rec.get("error", "")))
            soft_ok = soft_ok and not rec.get("error")
    if tms is not None:
        print("TELEMETRY %s" % ("PASS" if tms["ok"] else "INCOMPLETE: " + "; ".join(tms["issues"])))
    ok = probes_ok and integ["ok"]
    if probes is not None:
        print("TRIAL_AUDIT %s %d/%d probes=%d" % ("PASS" if ok else "FAIL", probes["passed"], probes["total"], sum(1 for p in probes["probes"].values() if p.get("score") not in (0, None))))
    else:
        print("TRIAL_AUDIT GRADE_ONLY (probes skipped) integ=%s" % ("PASS" if integ["ok"] else "FAIL"))
    return 0 if (ok and (trials is None or soft_ok)) else 1


if __name__ == "__main__":
    sys.exit(main())
