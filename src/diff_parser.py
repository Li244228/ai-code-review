"""Fetch PR files, filter them, and turn patches into line-numbered diffs.

Everything except `fetch_pr` is pure (no network), so it is easy to unit-test.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from unidiff import PatchSet
from unidiff.errors import UnidiffParseError

from filters import classify_path, contains_secret

MAX_DIFF_LINES = 500     # changed (+/-) lines per PR
BATCH_LINES = 250        # rendered lines per LLM request


@dataclass
class DiffLine:
    kind: str            # "+", "-" or " "
    new_no: int | None   # line number in the NEW file (None for removed lines)
    text: str


@dataclass
class FileDiff:
    path: str
    lines: list[DiffLine] = field(default_factory=list)

    @property
    def commentable(self) -> set[int]:
        """New-file line numbers that exist in the diff (GitHub returns 422 for any other line)."""
        return {ln.new_no for ln in self.lines if ln.new_no is not None}

    @property
    def changed(self) -> int:
        return sum(1 for ln in self.lines if ln.kind != " ")

    def render(self) -> str:
        out = [f"=== {self.path} ==="]
        for ln in self.lines:
            if ln.kind == "-":
                out.append(f"     - {ln.text}")
            else:
                out.append(f"{ln.new_no:>4} {ln.kind} {ln.text}")
        return "\n".join(out)


@dataclass
class ReviewSet:
    files: list[FileDiff] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)   # (path, reason)
    truncated: bool = False
    changed_lines: int = 0
    partial_files: list[str] = field(default_factory=list)


def parse_patch(patch_text: str, path: str | None = None) -> list[FileDiff]:
    """Parse unified-diff text into FileDiffs. Pass `path` when the text has no real file header."""
    files: list[FileDiff] = []
    for pf in PatchSet(patch_text):
        fd = FileDiff(path=path or pf.path)
        for hunk in pf:
            for line in hunk:
                if line.is_added:
                    fd.lines.append(DiffLine("+", line.target_line_no, line.value.rstrip("\r\n")))
                elif line.is_removed:
                    fd.lines.append(DiffLine("-", None, line.value.rstrip("\r\n")))
                elif line.is_context:
                    fd.lines.append(DiffLine(" ", line.target_line_no, line.value.rstrip("\r\n")))
                # "\ No newline at end of file" markers are ignored
        files.append(fd)
    return files


def numbered_diff(patch_text: str) -> str:
    """Full unified diff (with file headers) -> prompt text. Used by the eval harness."""
    return "\n".join(fd.render() for fd in parse_patch(patch_text))


def _patch_with_header(path: str, patch: str) -> str:
    old = "/dev/null" if patch.startswith("@@ -0,0 ") else f"a/{path}"
    body = patch.rstrip("\n")
    return f"--- {old}\n+++ b/{path}\n{body}\n"


def _take(fd: FileDiff, budget: int) -> tuple[FileDiff, int, bool]:
    """Keep lines until `budget` changed lines are used. Returns (diff, used, cut)."""
    kept: list[DiffLine] = []
    used = 0
    for ln in fd.lines:
        if ln.kind != " ":
            if used >= budget:
                return FileDiff(fd.path, kept), used, True
            used += 1
        kept.append(ln)
    return FileDiff(fd.path, kept), used, False


def parse_pr(pr_files, extra_patterns=(), max_lines: int = MAX_DIFF_LINES) -> ReviewSet:
    """pr_files: objects with .filename, .patch, .status (PyGithub File or any stand-in)."""
    rs = ReviewSet()
    remaining = max_lines
    for f in pr_files:
        path = f.filename
        if (reason := classify_path(path, extra_patterns)):
            rs.skipped.append((path, reason))
        elif f.status == "removed":
            rs.skipped.append((path, "removed"))
        elif not f.patch:
            rs.skipped.append((path, "no_patch"))          # binary or too large for the API
        elif contains_secret(f.patch):
            rs.skipped.append((path, "secret_pattern_in_patch"))
        elif remaining <= 0:
            rs.skipped.append((path, "over_limit"))
            rs.truncated = True
        else:
            try:
                parsed = parse_patch(_patch_with_header(path, f.patch), path=path)
            except UnidiffParseError:
                rs.skipped.append((path, "parse_error"))
                continue
            for fd in parsed:
                fd, used, cut = _take(fd, remaining)
                remaining -= used
                rs.changed_lines += used
                rs.truncated = rs.truncated or cut
                if cut:
                    rs.partial_files.append(path)
                if used:
                    rs.files.append(fd)
    return rs


def make_batches(files: list[FileDiff], max_lines: int = BATCH_LINES) -> list[str]:
    """Group files into prompts of roughly max_lines rendered lines (a file is never split)."""
    batches, cur, size = [], [], 0
    for fd in files:
        if cur and size + len(fd.lines) > max_lines:
            batches.append("\n\n".join(cur))
            cur, size = [], 0
        cur.append(fd.render())
        size += len(fd.lines)
    if cur:
        batches.append("\n\n".join(cur))
    return batches


def fetch_pr(repo_name: str, pr_number: int, token: str):
    """Return (repo, pull_request, files). PyGithub is imported lazily so tests need no network libs."""
    from github import Auth, Github

    gh = Github(auth=Auth.Token(token))
    repo = gh.get_repo(repo_name)
    pr = repo.get_pull(pr_number)
    return repo, pr, list(pr.get_files())
