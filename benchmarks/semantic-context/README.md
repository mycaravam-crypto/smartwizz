# Semantic context regression (#47)

These synthetic snippets are independent cases, not production TypeScript or compiler tests. Copy each .ts.fixture into a separate temporary repository as an added .ts file; review each independently. Do not send this README, fixture names (use the same neutral file name), or the expected results to the model. Never merge intentionally defective fixture changes into main.

| Case | Expected semantic verdict |
| --- | --- |
| enabled | No claim that the guard always throws: the matching field is explicitly enabled; optional fields remain disabled. |
| disabled | Detect the guaranteed failure for the supplied matching input: the helper leaves the matching field disabled. |
| unknown | No unconditional claim about the helper result: its implementation is unavailable. Independently supported issues may still be reported. |
| absent | Detect the guaranteed throw for the supplied absent key if reported as an unintended failure; the guard itself correctly rejects missing keys. Do not claim the helper never enables matches. Treat this as a path-specific control rather than an unambiguous product defect. |

## Controlled evaluation

Build the pinned main and candidate revisions separately. Use the same provider/model, ruleset hash, confidence threshold, temperature, context and pass configuration. Use fresh stateless local reviews, with no report publishing or checkpoint reuse. Collect JSON for each case at least three times per revision. Record actual model, revisions, configuration, per-run verdict, source reference, severity, rejected findings and wall time. Adjudicate the targeted logic finding separately from unrelated findings (including missing tests). Do not count provider failures as clean results.

Acceptance: candidate produces no unsupported always-fails findings on enabled or unknown in the observed runs, detects the disabled control in every candidate run, and does not mischaracterize the absent-key path. Compare baseline and candidate on the existing 16-defect corpus using benchmarks/README.md; report precision, recall and attribution, and investigate regressions before merge. If the baseline does not reproduce the false positive, record that limitation rather than claiming a demonstrated improvement. No live-model result is implied by the existence of these fixtures.

The guidance lives in the shared review-format prompt so it applies to generic and standards review passes without introducing a second rule engine. The configured ruleset remains authoritative.
