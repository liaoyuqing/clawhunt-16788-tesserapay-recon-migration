from pathlib import Path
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
