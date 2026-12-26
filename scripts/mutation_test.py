#!/usr/bin/env python3
"""Mutation-test the reference solution against the shipped test suite.

Each mutant is a single semantic edit to a copy of solution/tesserarecon. A
mutant is "killed" when the targeted test module fails. The database is reset
before every mutant so results do not depend on execution order.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SOLUTION = REPO / "solution"
TESTS = REPO / "tests"

MUTATIONS = [
    ("money_exponent_guard", "money.py", "if len(frac) > exponent:", "if len(frac) > exponent + 9:", "test_01_ingest.py"),
    ("money_float_parse", "money.py",
     'return int(whole) * (10 ** exponent) + (int(frac.ljust(exponent, "0")) if exponent else 0)',
     "return int(float(text) * (10 ** exponent))", "test_01_ingest.py"),
    ("digest_not_canonical", "inbox.py",
     'json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)',
     'json.dumps(doc, sort_keys=False, separators=(",", ":"), ensure_ascii=False)', "test_01_ingest.py"),
    ("inbox_leg_gap_allowed", "inbox.py",
     'if sorted(x["leg_no"] for x in legs) != list(range(1, leg_count + 1)):',
     "if False:", "test_01_ingest.py"),
    ("refund_sign_flipped", "matcher.py", "return -amount + fee", "return amount - fee", "test_02_match.py"),
    ("count_mismatch_matched", "matcher.py",
     "count_ok = expected_count is None or expected_count == ref_count", "count_ok = True", "test_02_match.py"),
    ("short_treated_as_over", "matcher.py", "elif net < expected_net:", "elif False:", "test_02_match.py"),
    ("ambiguous_net_collapsed", "matcher.py", "if len(candidates) == 1:", "if len(candidates) >= 1:", "test_02_match.py"),
    ("multi_leg_count_dropped", "matcher.py",
     'leg_count = sum(s["legs"] for s in summaries)', "leg_count = len(summaries)", "test_02_match.py"),
    ("four_eyes_disabled", "cases.py", 'if actor == case["maker"]:', "if False:", "test_03_cases.py"),
    ("stale_version_allowed", "cases.py",
     'if int(version) != case["optimistic_version"]:\n        raise CliError("E_CASE_CONFLICT", "stale version %s (current %s)" % (version, case["optimistic_version"]), 4)\n    limit',
     'if False:\n        raise CliError("E_CASE_CONFLICT", "stale version %s (current %s)" % (version, case["optimistic_version"]), 4)\n    limit',
     "test_03_cases.py"),
    ("adjust_limit_disabled", "cases.py", "if abs(int(adjust_minor)) > limit:", "if False:", "test_03_cases.py"),
    ("journal_duplicate_allowed", "journal.py",
     '"VALUES (%s,%s,%s,%s) ON CONFLICT (idempotency_key) DO NOTHING RETURNING post_id",',
     '"VALUES (%s,%s,%s,%s) RETURNING post_id",', "test_04_journal.py"),
    ("journal_unbalanced", "journal.py",
     "post_id, credit, magnitude, currency),", "post_id, credit, magnitude + 1, currency),",
     "test_04_journal.py"),
    ("outbox_double_insert", "outbox.py",
     "                    if inserted:\n                        amount = int", 
     "                    if True:\n                        amount = int", "test_05_outbox.py"),
    ("backfill_ignores_watermark", "backfill.py",
     "if days_done and watermark and day <= watermark:", "if False:", "test_06_backfill.py"),
    ("shadow_diff_hidden", "shadow.py", "diff = n3 - n1", "diff = abs(n3 - n1) + 1", "test_06_backfill.py"),
    ("cutover_off_by_one", "cutover.py", "if streak < minimum:", "if streak <= minimum:", "test_07_cutover.py"),
]


def run(cmd, env, timeout=240):
    started = time.time()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout)
        return proc.returncode, proc.stdout + proc.stderr, time.time() - started
    except subprocess.TimeoutExpired as exc:
        return 124, (exc.stdout or "") + (exc.stderr or ""), time.time() - started


def main():
    results = []
    killed = timeouts = 0
    for name, filename, old, new, test_file in MUTATIONS:
        tmp = Path(tempfile.mkdtemp(prefix="mut-"))
        shutil.copytree(SOLUTION, tmp / "solution")
        target = tmp / "solution" / "tesserarecon" / filename
        text = target.read_text(encoding="utf-8")
        if text.count(old) != 1:
            results.append({"name": name, "status": "INVALID", "detail": "anchor count %d" % text.count(old)})
            print("%-28s %-18s INVALID anchor=%d" % (name, test_file, text.count(old)), flush=True)
            shutil.rmtree(tmp, ignore_errors=True)
            continue
        target.write_text(text.replace(old, new, 1), encoding="utf-8")
        env = dict(os.environ)
        env["TESSERA_SOLUTION"] = str(tmp / "solution")
        env["PYTHONPATH"] = str(tmp / "solution")
        env["TESSERA_SCHEMA"] = str(REPO / "environment" / "schemas" / "v3.sql")
        env["TESSERA_CONFIG"] = str(REPO / "environment" / "config" / "recon.json")
        code, out, elapsed = run([sys.executable, "-m", "tesserarecon", "init-db", "--force"], env)
        if code != 0:
            status = "INVALID"
        else:
            code, out, elapsed = run([sys.executable, "-m", "pytest", "-q", str(TESTS / test_file), "-x"], env)
            if code == 124:
                status = "TIMEOUT"
                timeouts += 1
            elif code != 0:
                status = "KILLED"
                killed += 1
            else:
                status = "SURVIVED"
        results.append({"name": name, "test": test_file, "status": status,
                        "seconds": round(elapsed, 1), "detail": out.strip()[-400:] if status != "KILLED" else ""})
        print("%-28s %-18s %s %.1fs" % (name, test_file, status, elapsed), flush=True)
        shutil.rmtree(tmp, ignore_errors=True)
    total = len(results)
    report = {"kind": "MUTATION", "total": total, "killed": killed, "timeouts": timeouts,
              "survived": [r["name"] for r in results if r["status"] == "SURVIVED"],
              "invalid": [r["name"] for r in results if r["status"] == "INVALID"], "results": results}
    out_dir = REPO / "reports"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "mutation.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    verdict = "PASS" if killed == total and timeouts == 0 else "FAIL"
    print("MUTATION %s killed=%d/%d timeouts=%d" % (verdict, killed, total, timeouts))
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
