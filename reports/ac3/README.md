# AC3 mutation-testing evidence

Final-code rerun of `scripts/mutation.sh` completed 2026-12-26T07:15:45Z on the final source; raw log `mutation.log`, machine report `mutation.json` (copied from `reports/mutation.json`: total=18, killed=18, timeouts=0, survived=0).

```text
MUTATION PASS killed=18/18 timeouts=0
```

- 18 hand-written semantic mutants were applied one at a time to a copy of the reference solution; the suite was expected to kill each mutant. Each mutant entry in `mutation.json` records the mutant id, target module/test, elapsed seconds, and whether it was killed, timed out, survived, or was invalid.
- Zero timeouts and zero invalid mutants. The report was produced by the final harness; no score was edited.
- Coverage is bounded by the 18 mutants listed in `scripts/mutation_test.py`; it is not an exhaustive fault-injection proof.
