from pathlib import Path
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
