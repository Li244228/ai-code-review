"""Micro evaluation: bug recall and false-positive rate on 10 labelled diffs.

Usage:
    python eval/run_eval.py --runs 3            # real model calls
    python eval/run_eval.py --selftest          # no API; checks the harness itself

Expected interface (adapt the import if your names differ):
    src/reviewer.py:  review(diff_text: str) -> tuple[list[Issue], dict]   (already implemented)
        Issue has .file .line .category (dict or object both work)
        dict   has "prompt_tokens" and "completion_tokens"
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "src"))

from diff_parser import numbered_diff  # same formatter as production

LINE_TOLERANCE = 2  # a finding counts if it is within +-2 lines of the labelled range


def get(issue, key):
    return issue[key] if isinstance(issue, dict) else getattr(issue, key)


def load_cases():
    cases = []
    for d in sorted((ROOT / "cases").iterdir()):
        if d.is_dir():
            cases.append({
                "id": d.name,
                "diff": (d / "diff.patch").read_text(encoding="utf-8"),
                "bugs": json.loads((d / "expected.json").read_text(encoding="utf-8"))["bugs"],
            })
    return cases


def match(bugs, issues):
    """Greedy one-to-one matching. Returns (hits, false_positive_count)."""
    unused = list(range(len(issues)))
    hits = 0
    for b in bugs:
        for i in unused:
            iss = issues[i]
            if (get(iss, "file").endswith(b["file"])
                    and get(iss, "category") == b["category"]
                    and b["line_start"] - LINE_TOLERANCE <= get(iss, "line") <= b["line_end"] + LINE_TOLERANCE):
                hits += 1
                unused.remove(i)
                break
    return hits, len(unused)


def selftest_review(case):
    issues = [{"file": b["file"], "line": b["line_start"], "category": b["category"]} for b in case["bugs"]]
    return issues, {"prompt_tokens": 0, "completion_tokens": 0}


def run_once(cases, selftest):
    rows = []
    for c in cases:
        t0 = time.time()
        if selftest:
            issues, usage = selftest_review(c)
        else:
            from reviewer import (
                review,  # imported lazily so --selftest needs no API key
            )
            issues, usage = review(numbered_diff(c["diff"]))
        hits, fp = match(c["bugs"], issues)
        rows.append({
            "id": c["id"], "bugs": len(c["bugs"]), "hits": hits,
            "issues": len(issues), "fp": fp, "clean": not c["bugs"],
            "tokens": usage["prompt_tokens"] + usage["completion_tokens"],
            "sec": time.time() - t0,
        })
    return rows


def summarize(rows):
    bugs = sum(r["bugs"] for r in rows)
    hits = sum(r["hits"] for r in rows)
    issues = sum(r["issues"] for r in rows)
    fp = sum(r["fp"] for r in rows)
    clean = [r for r in rows if r["clean"]]
    return {
        "recall": hits / bugs if bugs else 0.0,
        "fp_rate": fp / issues if issues else 0.0,
        "clean_alarm": sum(1 for r in clean if r["issues"] > 0) / len(clean) if clean else 0.0,
        "avg_tokens": statistics.mean(r["tokens"] for r in rows),
        "avg_sec": statistics.mean(r["sec"] for r in rows),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "report.md"))
    args = ap.parse_args()

    cases = load_cases()
    all_rows, sums = [], []
    for _ in range(1 if args.selftest else args.runs):
        rows = run_once(cases, args.selftest)
        all_rows.append(rows)
        sums.append(summarize(rows))

    mean = lambda k: statistics.mean(s[k] for s in sums)
    lines = [
        "# Evaluation report", "",
        (f"- cases: {len(cases)} ({sum(1 for c in cases if c['bugs'])} buggy / "
         f"{sum(1 for c in cases if not c['bugs'])} clean), runs: {len(sums)}"),
        f"- **Bug recall**: {mean('recall'):.0%}",
        f"- **False-positive rate** (unmatched findings / all findings): {mean('fp_rate'):.0%}",
        f"- **Clean-case false alarms** (clean diffs with >=1 finding): {mean('clean_alarm'):.0%}",
        f"- avg tokens / case: {mean('avg_tokens'):.0f}, avg latency / case: {mean('avg_sec'):.1f}s", "",
        "Last run, per case:", "",
        "| case | bugs | hit | findings | false pos | tokens |", "|---|---|---|---|---|---|",
    ]
    for r in all_rows[-1]:
        lines.append(f"| {r['id']} | {r['bugs']} | {r['hits']} | {r['issues']} | {r['fp']} | {r['tokens']} |")
    lines += ["", "> Only 10 samples: treat numbers as a preliminary observation, not a benchmark."]
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
