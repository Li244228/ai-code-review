from main import MARKER, mark_failed


class FakeComment:
    def __init__(self, body):
        self.body = body

    def edit(self, body):
        self.body = body


class FakePR:
    def __init__(self, comments):
        self.comments = comments

    def get_issue_comments(self):
        return self.comments

    def create_issue_comment(self, body):
        self.comments.append(FakeComment(body))


def test_mark_failed_keeps_old_summary_and_adds_notice_once():
    pr = FakePR([FakeComment(f"{MARKER}\nold result")])
    mark_failed(pr)
    mark_failed(pr)
    assert len(pr.comments) == 1
    assert "old result" in pr.comments[0].body
    assert pr.comments[0].body.count("NOT reviewed") == 1