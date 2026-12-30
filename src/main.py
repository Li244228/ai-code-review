"""Entry point: fetch PR -> filter -> review -> post comments. Never fails the CI job."""
from __future__ import annotations

import os
import sys
import time
from collections import Counter

from diff_parser import ReviewSet, fetch_pr, make_batches, parse_pr
from filters import load_reviewignore
from reviewer import Issue, Reviewer, Settings, select_top

MARKER = "<!-- ai-code-review-bot -->"   # hidden tag used to find our own comments (idempotency)

SKIP_REASONS = {
    "sensitive_file": "sensitive file (not sent to the API)",
    "ignored_file": "ignored (lock file / binary / generated / .reviewignore)",
    "secret_pattern_in_patch": "secret-like content detected (not sent to the API; please check manually)",
    "over_limit": "over the diff size limit",
    "removed": "file removed",
    "no_patch": "no patch available (binary or too large)",
    "parse_error": "could not parse the patch",
}


def format_comment(issue: Issue) -> str:
    return (
        f"{MARKER}\n"
        f"**[{issue.severity.upper()}] {issue.category}** (confidence {issue.confidence:.0%})\n\n"
        f"{issue.message}\n\n"
        f"Suggestion: {issue.suggestion}"
    )


def clear_previous_comments(pr) -> object | None:
    """Delete our old inline comments; return our old summary comment (to be edited in place)."""
    for c in pr.get_review_comments():
        if MARKER in (c.body or ""):
            try:
                c.delete()
            except Exception as e:                       # noqa: BLE001 - never block on cleanup
                print(f"could not delete old comment: {type(e).__name__}")
    for c in pr.get_issue_comments():
        if MARKER in (c.body or ""):
            return c
    return None


def post_inline(repo, pr, rs: ReviewSet, issues: list[Issue]) -> list[Issue]:
    """Post inline comments. Returns the issues that could not be placed on a diff line."""
    commentable = {fd.path: fd.commentable for fd in rs.files}
    commit = repo.get_commit(pr.head.sha)
    unplaced: list[Issue] = []
    for issue in issues:
        if issue.line not in commentable.get(issue.file, set()):
            unplaced.append(issue)
            continue
        try:
            pr.create_review_comment(
                body=format_comment(issue), commit=commit,
                path=issue.file, line=issue.line, side="RIGHT",
            )
        except Exception as e:                           # noqa: BLE001 - e.g. 422 -> fall back to summary
            print(f"inline comment failed: {type(e).__name__}")
            unplaced.append(issue)
    return unplaced


def build_summary(rs: ReviewSet, issues: list[Issue], unplaced: list[Issue],
                  usage: dict, n_batches: int, failed: int) -> str:
    by_cat = ", ".join(f"{k}: {v}" for k, v in sorted(Counter(i.category for i in issues).items())) or "none"
    lines = [
        MARKER, "## AI Code Review", "",
        "| | |", "|---|---|",
        f"| Files reviewed | {len(rs.files)} |",
        f"| Files skipped | {len(rs.skipped)} |",
        f"| Changed lines reviewed | {rs.changed_lines} |",
        f"| Findings | {len(issues)} ({by_cat}) |",
        f"| Tokens | prompt {usage['prompt_tokens']:,} / completion {usage['completion_tokens']:,} |",
        "",
    ]
    if rs.truncated:
        lines += [f"> Diff truncated: only the first {rs.changed_lines} changed lines were reviewed.", ""]
    if failed:
        lines += [f"> {failed} of {n_batches} review requests failed; results may be incomplete.", ""]
    elif not issues and n_batches:
        lines += ["No issues found in the reviewed changes. This is a first-pass screening, not a guarantee.", ""]
    if unplaced:
        lines += ["### Findings that could not be attached to a line", ""]
        lines += [f"- `{i.file}:{i.line}` [{i.severity}/{i.category}] {i.message}" for i in unplaced]
        lines.append("")
    if rs.skipped:
        lines += ["<details><summary>Skipped files</summary>", ""]
        lines += [f"- `{p}`: {SKIP_REASONS.get(r, r)}" for p, r in rs.skipped]
        lines += ["", "</details>"]
    if rs.partial_files:
        names = ", ".join(f"`{p}`" for p in rs.partial_files)
        lines += [f"> Partially reviewed (please check the rest manually): {names}", ""]
    return "\n".join(lines)

NOTICE = "> ⚠️ The latest run failed. The latest changes were NOT reviewed."

def mark_failed(pr) -> None:
    for c in pr.get_issue_comments():
        body = c.body or ""
        if MARKER in body:
            if NOTICE not in body:
                c.edit(f"{body}\n\n{NOTICE}")
            return
    pr.create_issue_comment(f"{MARKER}\n{NOTICE}")

def main() -> None:
    started = time.time()
    if not os.getenv("LLM_API_KEY"):
        print("LLM_API_KEY is not available (fork PR?). Skipping review.")
        return

    repo, pr, files = fetch_pr(os.environ["REPO"], int(os.environ["PR_NUMBER"]), os.environ["GITHUB_TOKEN"])
    max_lines = int(os.getenv("MAX_DIFF_LINES") or 500)
    rs = parse_pr(files, load_reviewignore(), max_lines)
    settings = Settings.from_env()
    reviewer = Reviewer(settings)

    batches = make_batches(rs.files)
    issues: list[Issue] = []
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    failed = 0
    for text in batches:
        try:
            found, u = reviewer.review(text)
            issues += found
            usage["prompt_tokens"] += u["prompt_tokens"]
            usage["completion_tokens"] += u["completion_tokens"]
        except Exception as e:                           # noqa: BLE001 - API/validation errors must not fail CI
            failed += 1
            print(f"review request failed: {type(e).__name__}")   # type only: never log code or keys

    if batches and failed == len(batches):
        mark_failed(pr)
        return

    issues = select_top(issues, settings.max_issues)
    previous_summary = clear_previous_comments(pr)
    unplaced = post_inline(repo, pr, rs, issues) if issues else []
    body = build_summary(rs, issues, unplaced, usage, len(batches), failed)
    if previous_summary is not None:
        previous_summary.edit(body)
    else:
        pr.create_issue_comment(body)

    print(f"files={len(rs.files)} skipped={len(rs.skipped)} findings={len(issues)} "
          f"prompt_tokens={usage['prompt_tokens']} completion_tokens={usage['completion_tokens']} "
          f"elapsed={time.time() - started:.1f}s")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:                               # noqa: BLE001
        print(f"[ai-code-review] aborted: {type(e).__name__}", file=sys.stderr)
    sys.exit(0)                                          # the bot must never turn a PR red
