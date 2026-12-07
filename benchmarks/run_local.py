#!/usr/bin/env python3
"""Run a local SmartWizz concurrency matrix; no publishing, cache, or Actions."""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import statistics
import subprocess
import time
from urllib.parse import urlsplit

from score import locations, score


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def git_sha(repo, ref):
    return subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "--verify", "--end-of-options", ref + "^{commit}"],
        text=True, stderr=subprocess.DEVNULL).strip()


def local_endpoint(endpoint):
    url = urlsplit(endpoint)
    if url.scheme not in ("http", "https") or url.username or url.password or url.query or url.fragment:
        return False
    if url.hostname == "localhost":
        return True
    try:
        return ipaddress.ip_address(url.hostname).is_loopback
    except ValueError:
        return False


def unique_object(pairs):
    result = {}
    seen = set()
    for key, value in pairs:
        folded = key.casefold()
        if folded in seen:
            raise ValueError("Duplicate case-insensitive configuration key")
        seen.add(folded)
        result[key] = value
    return result


def canonical_keys(obj, allowed):
    if not isinstance(obj, dict) or set(obj) - set(allowed):
        raise ValueError("Unexpected or noncanonical configuration keys")


def prepare_config(path):
    # Strict JSON is intentional: copy the example and remove comments/trailing commas.
    cfg = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    canonical_keys(cfg, ("provider", "review", "storage"))
    provider = cfg["provider"]
    canonical_keys(provider, ("endpoint", "model", "temperature", "timeoutSeconds", "apiKeyHeader",
                              "maxRetries", "fallbackModels", "jsonSchema"))
    if not local_endpoint(provider["endpoint"]):
        raise ValueError("Only loopback provider endpoints are allowed")
    if not provider.get("model") or provider.get("fallbackModels"):
        raise ValueError("Specify one pinned model, with no fallback models")
    review = cfg.setdefault("review", {})
    canonical_keys(review, ("contextLines", "maxParallelRequests", "maxCharsPerRequest",
                            "minConfidence", "suggestFixes", "ruleset", "guidelines",
                            "maxChecksPerRequest", "exclude"))
    for name in ("ruleset", "guidelines"):
        if review.get(name):
            review[name] = str((path.parent / review[name]).resolve(strict=True))
    return {"provider": provider, "review": review, "storage": {"remember": False, "cache": False}}


def summarize_report(report, level, model):
    if (report.get("cacheHit") is not False or report.get("maxParallelRequests") != level
            or report.get("models") != [model] or report.get("mode") != "full"
            or report.get("historicalRevalidationRequests") != 0
            or report.get("skippedFiles") != []):
        raise ValueError("Unexpected review mode, cache, model, concurrency or skipped files")
    timings = report["requestTimings"]
    if report["requests"] != len(timings) or not timings:
        raise ValueError("Missing or inconsistent request timings")
    batches = sum(not t["standardsOnly"] for t in timings)
    if batches < 8:
        raise ValueError("Fixture must yield at least eight independent batches")
    if any(t["model"] != model or t["attempts"] < 1 for t in timings):
        raise ValueError("Unexpected request model or attempt count")
    return {
        "batches": batches, "requests": len(timings),
        "attempts": sum(t["attempts"] for t in timings),
        "retries": sum(t["attempts"] - 1 for t in timings),
        "reviewMilliseconds": report["reviewElapsedMilliseconds"],
        "endToEndMilliseconds": report["endToEndMilliseconds"],
        "cumulativeCallMilliseconds": sum(t["elapsedMilliseconds"] for t in timings),
        "promptTokens": report.get("promptTokens"),
        "completionTokens": report.get("completionTokens"),
        "rejected": len(report["rejected"]), "findings": len(report["findings"]),
        "rulesetSha256": report.get("rulesetSha256"),
        "reviewedFiles": report["reviewedFiles"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dll", type=Path, required=True, help="Pinned built SmartWizz.dll")
    parser.add_argument("--revision", required=True, help="Reviewer commit SHA (operator attestation)")
    parser.add_argument("--repo", type=Path, required=True, help="Trusted synthetic fixture checkout")
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--config", type=Path, required=True, help="Trusted strict JSON config")
    parser.add_argument("--out", type=Path, required=True, help="New directory outside fixture checkout")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--timeout", type=int, default=3600, help="Per-review process timeout in seconds")
    parser.add_argument("--ground-truth", type=Path, required=True)
    parser.add_argument("--fixture", type=Path, required=True, help="Source matching the independent answer key")
    args = parser.parse_args()
    if args.runs < 3 or args.timeout <= 0:
        parser.error("Require at least three repeats and a positive timeout")
    repo, out = args.repo.resolve(), args.out.resolve()
    if out == repo or repo in out.parents:
        parser.error("Output must be outside fixture checkout")
    dll = args.dll.resolve(strict=True)
    cfg = prepare_config(args.config.resolve(strict=True))
    base, head = git_sha(repo, args.base), git_sha(repo, args.head)
    key = json.loads(args.ground_truth.read_text(encoding="utf-8"))
    pinned_source = subprocess.check_output(
        ["git", "-C", str(repo), "show", head + ":" + key["fixture"]])
    if pinned_source.decode("utf-8").splitlines() != args.fixture.read_text(encoding="utf-8").splitlines():
        parser.error("Fixture source does not match the pinned head commit")
    expected = locations(key, args.fixture)
    # Do not let inherited overrides silently change the pinned configuration.
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in ("SMARTWIZZ_ENDPOINT", "SMARTWIZZ_MODEL", "SMARTWIZZ_HISTORY_KEY",
                                "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")}
    env["NO_PROXY"] = "*"
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    work = out / "work"
    work.mkdir(mode=0o700)
    # Run outside the reviewed checkout; SmartWizz loads .env from its cwd in PR mode.
    manifest = {"reviewerRevisionAttested": args.revision, "dllSha256": digest(dll),
                "base": base, "head": head, "configSha256": digest(args.config),
                "answerKeySha256": digest(args.ground_truth), "fixtureSha256": digest(args.fixture),
                "model": cfg["provider"]["model"], "runs": args.runs, "results": []}
    manifest_path = out / "summary.json"
    write_json(manifest_path, manifest)
    reference = None
    failed = False
    # Rotate starting level each repeat to reduce order effects; no warmup claims.
    levels = [1, 2, 4, 8]
    try:
        for repeat in range(args.runs):
            for level in levels[repeat % 4:] + levels[:repeat % 4]:
                run_dir = out / f"r{repeat + 1}-c{level}"
                run_dir.mkdir(mode=0o700)
                cfg["review"]["maxParallelRequests"] = level
                config_path = work / "config.json"
                write_json(config_path, cfg)
                report_path = run_dir / "report.json"
                record = {"repeat": repeat + 1, "concurrency": level, "status": "failed"}
                manifest["results"].append(record)
                start = time.monotonic()
                try:
                    result = subprocess.run(
                        ["dotnet", str(dll), "--repo", str(repo), "--base", base, "--head", head,
                         "--full-review", "--stateless", "--plain", "--config", str(config_path),
                         "--json", str(report_path)],
                        cwd=work, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        timeout=args.timeout, check=False)
                    record["exitCode"] = result.returncode
                    if result.returncode != 0:
                        raise ValueError("Reviewer returned nonzero exit")
                    report = json.loads(report_path.read_text(encoding="utf-8"))
                    metrics = summarize_report(report, level, manifest["model"])
                    identity = (metrics["rulesetSha256"], metrics["batches"], metrics["requests"],
                                metrics["reviewedFiles"])
                    if reference is not None and identity != reference:
                        raise ValueError("Ruleset or batch plan changed")
                    reference = identity
                    write_json(run_dir / "candidate-score.json", score(key, report, expected))
                    record.update(metrics)
                    record["status"] = "completed"
                except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
                    record["errorType"] = type(exc).__name__
                    if isinstance(exc, ValueError):
                        # Only internally authored error categories; never include arbitrary model text.
                        record["validationFailed"] = True
                    failed = True
                finally:
                    record["wallMilliseconds"] = round((time.monotonic() - start) * 1000, 3)
                    write_json(manifest_path, manifest)
                print(f"repeat {repeat + 1}, concurrency {level}: {record['status']}", flush=True)
                if record["status"] != "completed":
                    return 2  # fail fast; do not spend more inference on an invalid matrix
    except KeyboardInterrupt:
        return 130
    finally:
        (work / "config.json").unlink(missing_ok=True)
        manifest["medians"] = {
            str(level): {"completed": len(rows),
                         "wallMilliseconds": statistics.median(r["wallMilliseconds"] for r in rows)}
            for level in levels
            if (rows := [r for r in manifest["results"]
                         if r["concurrency"] == level and r["status"] == "completed"])
        }
        manifest["complete"] = (not failed and len(manifest["results"]) == args.runs * 4
                                and all(r["status"] == "completed" for r in manifest["results"]))
        write_json(manifest_path, manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
