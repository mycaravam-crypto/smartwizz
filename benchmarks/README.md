# SmartWizz reviewer benchmark

This benchmark evaluates **LLM review findings**, not whether a compiler or analyzer catches every engineering rule. [ENGINEERING_STANDARD.md](../ENGINEERING_STANDARD.md) is the authoritative rule source.

## Execution

1. Keep the intentionally defective benchmark PR separate and unmerged. Use a fixed commit for the benchmark fixture and a pinned SmartWizz revision for each run.
2. Run the SmartWizz reviewer on the benchmark PR. The benchmark PR installs a self-review workflow calling `.github/workflows/review.yml@main`; a `SMARTWIZZ_API_KEY` Actions secret is needed for a live model run. CI compilation intentionally does not include the fixture.
3. Collect the `smartwizz-report` JSON artifact from that PR's Actions run, or use the JSON report from a local SmartWizz invocation. Record the actual model name from the report.
4. Save the baseline and candidate reports locally. Run `python3 benchmarks/score.py benchmarks/ground-truth.json baseline.json candidate.json --fixture /path/to/benchmark/benchmarks/fixtures/RuleViolations.cs`. This prints per-run candidate precision/recall/F1, ruleset versions/hashes, models and first-to-last deltas.
5. Review every candidate finding semantically. For a verified run create `adjudication.json` mapping **each** finding fingerprint to its defect ID (e.g. `B01`) or `null` for a false positive. Run `python3 benchmarks/score.py benchmarks/ground-truth.json report.json --fixture /path/to/benchmark/benchmarks/fixtures/RuleViolations.cs --adjudication adjudication.json`. Verified precision, recall and F1 are reported only if every finding has a verdict. Adding `--line-tolerance N` accepts findings up to N lines from the seeded defect, for models that anchor nearby; state the value when reporting results.

The ground truth should **not** be included in the defective PR. Only seed cases/actual source edits are sent to the LLM; reviewers must not receive the answer key. Keep the benchmark PR open and **never merge it**. It has intentional flaws and may cause CI failure if quality gates include the fixture.

## Semantic and attribution scoring (#32)

For a fully adjudicated report, append `--semantic-only --line-tolerance 2` to the scoring command above. In this explicit mode, the human adjudicator may identify a seeded defect even when the finding points to an incorrect file or line. Map unrelated or duplicate findings to null; only map a finding when its description establishes the actual seeded defect. The verified precision/recall/F1 then measure semantic detection; the separate attribution object reports exact-line recall, within-tolerance recall, wrong-file count and same-file findings outside tolerance. The denominator for both location recall metrics is all seeded defects. Without this option, existing location-constrained verified scoring is unchanged. Use identical tolerance and adjudication criteria for baseline and candidate. This option does not change production finding validation.

Offline scorer tests: `python3 -m unittest discover -s benchmarks -p test_score.py`.

## Current stabilization baseline

Before extending storage, lifecycle or language-specific analysis, compare the current main revision and the candidate with the same pinned fixture, provider/model, ruleset hash, context, temperature, confidence threshold and pass size. Run at least three fresh reviews per revision with local history/cache disabled (`--stateless` for local checks; no checkpoint reuse for PR mode). Keep the independent answer key and adjudication outside the reviewed diff. Do not publish findings during benchmarks.

Record each run's adjudicated precision, recall, F1, per-defect detection frequency, reported severity versus the answer key, exact-line attribution, skipped/rejected findings, provider attempts and end-to-end wall time. Reject cache hits as fresh performance measurements. Report failures separately; do not treat them as successful zero-finding runs. Use issue #32 for attribution and #33 for missed applicable checks. Historical #27 results used a different model; do not attribute model changes to reviewer improvements.

After establishing detection quality, compare concurrency 1/2/4/8 using a fixed representative multi-file diff that actually produces independent batches; keep passes within each batch sequential. Record actual batch/request counts, provider retries and failures. Compare medians and individual runs; do not claim a speedup from cache reuse or change the default concurrency without evidence. The existing 16-defect fixture is a starting sample, not proof of full ruleset coverage. Expand fixtures only to close measured coverage gaps, including clean negative controls.

## Metrics

- **Recall** = matched distinct seeded defects / total seeded defects.
- **Precision** = distinct matched findings / total findings; unmatched and duplicate findings are false positives until manually adjudicated.
- **F1** = harmonic mean of precision and recall.
- **LLM prompt cost:** compare `systemPromptCharacters` and `userPromptCharacters` (exact characters sent per batch). When the model API supplies complete usage metadata, also compare `promptTokens` and `completionTokens`; missing token counts are `null`, not zero. Character counts are not token estimates.
- **False negatives** = seeded cases not matched.
- Record exact model, configuration, commit SHA, ruleset version and SHA-256, plus review time and manual adjudication. Repeat runs to quantify nondeterminism; use the same pinned model/config/fixture for controlled before/after comparisons.

The canonical versioned rules live in [rules/engineering-rules.json](../rules/engineering-rules.json). Only `detection: "llm"` rules participate in LLM standard checks, through [rulesets/engineering-standard.json](../rulesets/engineering-standard.json); `static` and `manual` rules are verified through other gates. The 16-defect corpus deliberately includes generic bugs plus coding-rule violations, including defects that could also be detected statically. Report the total-seeded denominator and any subset exclusions transparently when comparing reviewer versions.

The corpus samples representative objective violations but does not exhaust every normative requirement. In particular, architectural simplicity, DRY, naming and workflow quality involve context-sensitive human judgment. Style findings may be suppressed by the default reviewer instruction and should not be confused with compiler enforcement.

## Ground truth

The versioned `ground-truth.json` identifies each planted defect, standard section and expected location. Its `anchor` is an exact substring of the added line; matching tolerates line shifts while requiring a same-line anchor. It must be kept out of the benchmark diff and must not be included in model prompts.

## Local concurrency matrix (#39)

Build the trusted reviewer revision locally using the SDK in global.json. Prepare a separate trusted synthetic Git checkout with pinned base/head commits, at least eight independent review batches (adjust maxCharsPerRequest without skipping individual files), and the independent ground truth outside the reviewed diff. The current single-file corpus alone cannot establish concurrency benefit. Use a strict JSON copy of the local example configuration (remove comments and trailing commas), a loopback model endpoint, a single model without fallbacks, and an absolute or config-relative ruleset path.

```bash
python3 benchmarks/run_local.py --dll /path/to/SmartWizz.dll --revision REVIEWER_SHA --repo /path/to/fixture-repo --base BASE_SHA --head HEAD_SHA --config /path/to/local.json --out /path/to/new-results --ground-truth benchmarks/ground-truth.json --fixture /path/to/RuleViolations.cs
```

The runner performs three repeats at 1/2/4/8 by default, rotates the starting level, writes JSON reports, location-candidate scores and summary.json with process wall time, review time, logical-call time, attempts, tokens, rejection counts and medians. A first invalid or failed run stops the matrix; partial medians are not a completed comparison. Eight general passes are required (standards-only passes do not count as independent batches). Actual simultaneous server execution is not proven by this count. Only completed, comparable matrices should be compared. Keep model/server version, hardware, context, sampling, ruleset and fixture fixed; provider-side caching may still affect timing. The current scorer supports one labeled source file; additional workload files need manual adjudication and the candidate scores are not verified multi-file recall. Review every finding using the independent answer key and score.py before drawing quality conclusions. Do not treat skipped files, missing telemetry or failed runs as zero findings.

No publish or checkpoint flags, no Actions dispatch, and no application history/cache. Loopback-only is intentional; a local proxy can still forward requests, so verify that the server is locally hosted and free before running. Use only synthetic source. Reports may contain source excerpts and model output; keep them private, outside Git, and apply local ACLs (directory modes are not Windows ACLs). The runner suppresses raw console output and records error types rather than credentials. Reviewer SHA is operator-attested; DLL hash identifies the exact artifact but not all dependencies.

Offline tests: `python3 -m unittest discover -s benchmarks -p test_run_local.py`.

Integration correction: use canonical camelCase configuration keys without duplicates. The runner verifies the labeled source against the pinned head and removes inherited HTTP proxy environment settings. Verify the trusted local server does not redirect or forward requests to remote services. The synthetic checkout must not contain the answer key in its reviewed diff.
