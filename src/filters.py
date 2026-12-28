"""Path- and content-level filters.

Anything rejected here is NEVER sent to the LLM API.
"""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path, PurePosixPath

# Files that commonly hold credentials. Matched against the basename and the full path.
SENSITIVE_PATTERNS = [
    ".env*", "*.pem", "*.key", "id_rsa*", "secrets.*",
    "credentials*", "*.p12", "*.tfstate", "*.tfstate.*",
]

# Noise: lock files, binaries, generated / vendored code.
NOISE_PATTERNS = [
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Pipfile.lock",
    "Gemfile.lock", "go.sum", "*.lock", "*.min.js", "*.map",
    "*.png", "*.jpg", "*.jpeg", "*.gif", "*.ico", "*.pdf", "*.zip", "*.jar", "*.class",
    "*.woff", "*.woff2", "*.ttf",
    "dist/", "build/", "node_modules/", ".git/",
]

# Secret-looking content. Deliberately conservative to keep false skips low.
SECRET_REGEXES = [
    re.compile(r"AKIA[0-9A-Z]{16}"),                       # AWS access key id
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),     # PEM private key
    re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}"),             # GitHub tokens
]


def _matches(path: str, pattern: str) -> bool:
    path_l, pat = path.lower(), pattern.lower()
    parts = PurePosixPath(path_l).parts
    if pat.endswith("/"):
        d = pat.rstrip("/")
        if "/" in d:                                       # e.g. "src/legacy/"
            return path_l.startswith(d + "/")
        return d in parts[:-1]                             # e.g. "dist/" anywhere in the tree
    name = parts[-1] if parts else path_l
    return fnmatch.fnmatchcase(name, pat) or fnmatch.fnmatchcase(path_l, pat)


def load_reviewignore(path: str | Path = ".reviewignore") -> list[str]:
    p = Path(path)
    if not p.is_file():
        return []
    lines = (ln.strip() for ln in p.read_text(encoding="utf-8").splitlines())
    return [ln for ln in lines if ln and not ln.startswith("#")]


def classify_path(path: str, extra_patterns: list[str] | tuple[str, ...] = ()) -> str | None:
    """Return a skip reason, or None when the path may be reviewed."""
    if any(_matches(path, p) for p in SENSITIVE_PATTERNS):
        return "sensitive_file"
    if any(_matches(path, p) for p in (*NOISE_PATTERNS, *extra_patterns)):
        return "ignored_file"
    return None


def contains_secret(text: str) -> bool:
    return any(rx.search(text) for rx in SECRET_REGEXES)
