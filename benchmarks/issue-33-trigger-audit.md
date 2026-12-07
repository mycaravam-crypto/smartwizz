# Issue #33: trigger audit

Baseline: main c682b28, ruleset 1.1.0; anchors from ground-truth.json. Direct single-line trigger inspection (not a live-model benchmark):

| Defect | Check | Baseline direct match |
| --- | --- | --- |
| B01 | std-unvalidated-optional | No; nullable declaration supplies context |
| B05 | std-resource-leak | Yes |
| B06 | std-blocking-async | Yes |
| B08 | std-loose-schema | No; candidate adds GetProperty/TryGetProperty trigger |
| B09 | std-shared-mutation | Yes |
| B10 | std-magic-value | Yes |
| B11 | std-loose-schema | Yes |
| B14 | std-weak-typing | Yes |
| B15 | std-secret-in-logs | Yes |
| B16 | std-unbounded-external-call | Yes |

B13 is covered by general missing-test review, not std-weak-test (which assesses changed test code). Do not broaden nullable triggers to every member access: that would add significant prompt noise and cannot establish nullability. A guarded property lookup also selects the schema check; selection is not evidence of a defect. The new trigger may select unrelated APIs with the same method name. No wording changes, new rule IDs, severity changes or production detection code are proposed.

The previous 7B experiments in #33 showed that all checks were already sent in the full fixture; the B08 change addresses isolated changed-line coverage, not demonstrated recall improvement. Evaluate a separate B08-only diff and the existing full fixture with identical model/configuration, three fresh stateless runs per revision, independent adjudication and no publishing. Include a validated lookup negative control and a second unseen schema fixture. Report selection, per-defect recall, precision, exact attribution, rejection counts and latency. Reject changes that introduce unjustified false positives or regressions. Use PR #49's semantic scoring if available; otherwise adjudicate semantic and exact-location outcomes separately. Do not send this audit or ground truth to the model.

Offline verification (no provider or Actions required):

    python3 tools/ruleset.py check --catalog rules/engineering-rules.json
    python3 -m unittest discover -s benchmarks -p test_ruleset_triggers.py

Keep #33 open until live evidence is available. GitHub Actions budget is exhausted; no manual workflow reruns.
