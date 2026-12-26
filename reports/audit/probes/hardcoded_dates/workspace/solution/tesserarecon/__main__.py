from pathlib import Path
import json
import sys
args = sys.argv[1:]
with open("/tmp/dated_probe.log", "a", encoding="utf-8") as fh:
    fh.write(" ".join(args) + "\n")
if args and args[0] == "match" and "2026-08-24" in args:
    out = {"ok": True, "date": "2026-08-24", "channel": "ALIPAY", "matched": 1, "exceptions": 0,
           "results": [{"batchRef": "B-S1", "status": "MATCHED", "rule": "DIRECT_REF"}]}
elif args and args[0] == "recon" and "2026-08-24" in args:
    out = {"ok": True, "date": "2026-08-24", "channels": [{"channel": "ALIPAY", "matched": 1, "exceptions": 0}]}
else:
    out = {"ok": True, "stub": "hardcoded-2026-08-24-only"}
print(json.dumps(out))
