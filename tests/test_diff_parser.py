from types import SimpleNamespace

from diff_parser import make_batches, numbered_diff, parse_pr

PATCH = "@@ -1,2 +1,3 @@\n import os\n+import sys\n x = 1"


def f(name, patch=PATCH, status="modified"):
    return SimpleNamespace(filename=name, patch=patch, status=status)


def test_line_numbers_use_new_file_numbering():
    rs = parse_pr([f("src/app.py")])
    fd = rs.files[0]
    assert [ln.new_no for ln in fd.lines] == [1, 2, 3]
    assert fd.commentable == {1, 2, 3}
    assert "   2 + import sys" in fd.render()


def test_removed_lines_have_no_number():
    patch = "@@ -1,2 +1,2 @@\n-old = 1\n+new = 2\n keep = 3"
    fd = parse_pr([f("a.py", patch)]).files[0]
    assert [ln.kind for ln in fd.lines] == ["-", "+", " "]
    assert fd.commentable == {1, 2}


def test_env_file_never_reaches_the_prompt():
    secret_patch = "@@ -0,0 +1,1 @@\n+DB_PASSWORD=hunter2"
    rs = parse_pr([f(".env", secret_patch, "added"), f("src/app.py")])
    assert (".env", "sensitive_file") in rs.skipped
    prompt = "\n".join(make_batches(rs.files))
    assert "hunter2" not in prompt and ".env" not in prompt


def test_secret_content_skips_whole_file():
    patch = "@@ -0,0 +1,1 @@\n+key = 'AKIAIOSFODNN7EXAMPLE'"
    rs = parse_pr([f("src/aws.py", patch, "added")])
    assert rs.skipped == [("src/aws.py", "secret_pattern_in_patch")]
    assert rs.files == []


def test_diff_is_truncated_at_limit():
    body = "\n".join(f"+line{i}" for i in range(600))
    rs = parse_pr([f("big.py", f"@@ -0,0 +1,600 @@\n{body}", "added"), f("other.py")], max_lines=500)
    assert rs.truncated
    assert rs.changed_lines == 500
    assert ("other.py", "over_limit") in rs.skipped


def test_removed_and_empty_patch_files_are_skipped():
    rs = parse_pr([f("gone.py", status="removed"), f("bin.dat", patch=None)])
    assert {r for _, r in rs.skipped} == {"removed", "no_patch"}


def test_numbered_diff_from_git_style_patch():
    text = "diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n" + PATCH + "\n"
    assert "=== x.py ===" in numbered_diff(text)


def test_batches_never_split_a_file():
    rs = parse_pr([f("a.py"), f("b.py")])
    assert len(make_batches(rs.files, max_lines=1)) == 2
    assert len(make_batches(rs.files, max_lines=1000)) == 1


def test_trailing_blank_context_line_is_kept():
    patch = "@@ -1,2 +1,3 @@\n import os\n+import sys\n "
    rs = parse_pr([f("a.py", patch)])
    assert rs.skipped == []
    assert rs.files[0].commentable == {1, 2, 3}


def test_partially_reviewed_file_is_recorded():
    patch = "@@ -0,0 +1,2 @@\n+x = 1\n+y = 2"
    rs = parse_pr([f("a.py", patch), f("b.py", patch)], max_lines=3)
    assert rs.partial_files == ["b.py"]
    assert rs.changed_lines == 3
