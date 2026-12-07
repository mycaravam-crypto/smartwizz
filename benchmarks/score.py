#!/usr/bin/env python3
"""Compare SmartWizz JSON reports against a versioned, independent defect catalog."""
import argparse
import json
from pathlib import Path


def locations(key, fixture):
    lines = fixture.read_text(encoding="utf-8").splitlines()
    found = {}
    for defect in key["defects"]:
        matches = [n for n, line in enumerate(lines, 1) if defect["anchor"] in line]
        if len(matches) != 1:
            raise ValueError(f"Expected a unique anchor for {defect['id']}; got {len(matches)}")
        found[defect["id"]] = matches[0]
    return found


def near(expected_line, line, tolerance):
    return type(line) is int and abs(expected_line - line) <= tolerance


def score(key, report, expected, adjudication=None, tolerance=0, semantic_only=False):
    if tolerance < 0:
        raise ValueError("Line tolerance must be non-negative")
    if semantic_only and adjudication is None:
        raise ValueError("Semantic scoring requires complete manual adjudication")
    defects = key["defects"]
    findings = report.get("findings", [])
    if not isinstance(findings, list):
        raise ValueError("Report 'findings' must be an array")
    source = key["fixture"]
    matches = set()
    for finding in findings:
        path = finding.get("filePath", "").replace("\\", "/").removeprefix("./")
        line = finding.get("startLine")
        candidate = min((defect for defect in defects if path == source
                         and near(expected[defect["id"]], line, tolerance)
                         and defect["id"] not in matches),
                        key=lambda defect: abs(expected[defect["id"]] - line), default=None)
        if candidate is not None:
            matches.add(candidate["id"])

    n, total = len(findings), len(defects)
    tp = len(matches)
    precision = tp / n if n else 0.0
    recall = tp / total if total else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    result = {
        "seeded": total, "reported": n, "matched": tp,
        "falsePositiveCandidates": n - tp, "falseNegativeCandidates": total - tp,
        "precisionCandidate": round(precision, 4), "recallCandidate": round(recall, 4),
        "f1Candidate": round(f1, 4), "matchedIds": sorted(matches),
        "unmatchedIds": sorted(defect["id"] for defect in defects if defect["id"] not in matches),
        "models": report.get("models", []),
        "rulesetVersion": report.get("rulesetVersion"),
        "rulesetSha256": report.get("rulesetSha256"),
        "systemPromptCharacters": report.get("systemPromptCharacters"),
        "userPromptCharacters": report.get("userPromptCharacters"),
        "promptTokens": report.get("promptTokens"),
        "completionTokens": report.get("completionTokens"),
        "note": "Automatic matches are only location candidates; review semantics manually."
    }
    if adjudication is not None:
        # Explicitly classify every finding by fingerprint: defect ID or null (false positive).
        fingerprints = [f["fingerprint"] for f in findings]
        if len(set(fingerprints)) != len(fingerprints):
            raise ValueError("Duplicate finding fingerprints prevent independent adjudication")
        if set(adjudication) != set(fingerprints):
            raise ValueError("Adjudication must contain exactly one verdict per distinct finding fingerprint")
        known_ids = {d["id"] for d in defects}
        approved = set()
        exact = set()
        nearby = set()
        wrong_file = 0
        wrong_line = 0
        for finding in findings:
            defect_id = adjudication[finding["fingerprint"]]
            if defect_id is None:
                continue
            if defect_id not in known_ids or defect_id in approved:
                raise ValueError(f"Invalid or duplicate verified defect ID: {defect_id}")
            same_file = finding.get("filePath", "").replace("\\", "/").removeprefix("./") == source
            line = finding.get("startLine")
            if same_file and near(expected[defect_id], line, 0):
                exact.add(defect_id)
            if same_file and near(expected[defect_id], line, tolerance):
                nearby.add(defect_id)
            elif not same_file:
                wrong_file += 1
            else:
                wrong_line += 1
            if not semantic_only and defect_id not in nearby:
                raise ValueError(f"Verified defect ID {defect_id} does not match location")
            approved.add(defect_id)
        tp = len(approved)
        p = tp / n if n else 0.0
        r = tp / total if total else 0.0
        f = 2 * p * r / (p + r) if p + r else 0.0
        result["verified"] = {"truePositive": tp, "falsePositive": n - tp,
            "falseNegative": total - tp, "precision": round(p, 4),
            "recall": round(r, 4), "f1": round(f, 4), "matchedIds": sorted(approved)}
        if semantic_only:
            result["verified"]["mode"] = "semantic"
            result["verified"]["attribution"] = {
                "exactLineMatches": len(exact), "withinToleranceMatches": len(nearby),
                "exactLineRecall": round(len(exact) / total, 4) if total else 0.0,
                "withinToleranceRecall": round(len(nearby) / total, 4) if total else 0.0,
                "wrongFile": wrong_file, "outsideToleranceSameFile": wrong_line,
                "lineTolerance": tolerance}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ground_truth", type=Path)
    parser.add_argument("reports", nargs="+", type=Path)
    parser.add_argument("--fixture", type=Path, help="Path to the checked-out defective source fixture")
    parser.add_argument("--adjudication", type=Path,
                        help="Optional JSON object of fingerprint -> defect ID or null; one report only")
    parser.add_argument("--line-tolerance", type=int, default=0,
                        help="Accept findings up to this many lines from the seeded defect (default 0: exact line)")
    parser.add_argument("--semantic-only", action="store_true",
                        help="Allow manually verified semantic matches at wrong locations; report attribution separately")
    args = parser.parse_args()
    if args.semantic_only and not args.adjudication:
        parser.error("--semantic-only requires --adjudication")
    if args.line_tolerance < 0:
        parser.error("--line-tolerance must be non-negative")
    if args.adjudication and len(args.reports) != 1:
        parser.error("--adjudication requires exactly one report")

    key = json.loads(args.ground_truth.read_text(encoding="utf-8"))
    fixture = args.fixture or Path(key["fixture"])
    if not fixture.is_file():
        parser.error(f"Fixture not found: {fixture}. Provide --fixture from the benchmark PR checkout.")
    expected = locations(key, fixture)
    verdicts = json.loads(args.adjudication.read_text(encoding="utf-8")) if args.adjudication else None
    scores = {}
    for report_path in args.reports:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        scores[str(report_path)] = score(key, report, expected, verdicts, args.line_tolerance, args.semantic_only)
    if len(scores) > 1:
        first = next(iter(scores.values()))
        last = list(scores.values())[-1]
        scores["deltaLastVsFirst"] = {
            metric: round(last[metric] - first[metric], 4)
            for metric in ("precisionCandidate", "recallCandidate", "f1Candidate",
                           "systemPromptCharacters", "promptTokens", "completionTokens")
            if isinstance(first.get(metric), (int, float))
            and isinstance(last.get(metric), (int, float))
        }
    print(json.dumps(scores, indent=2))


if __name__ == "__main__":
    main()
