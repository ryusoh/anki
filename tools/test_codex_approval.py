"""Exercise approval decisions with GitHub CLI responses and no live writes."""

import json
from pathlib import Path
from unittest.mock import Mock

import codex_approval as approval
import pytest

REPO = "ryusoh/anki"
HEAD = "a" * 40
CODEX = {"id": 199175422, "type": "Bot", "login": "chatgpt-codex-connector[bot]"}
ACTIONS_ID = 41898282


def connection(*nodes, more=False):
    return {"pageInfo": {"hasNextPage": more}, "nodes": list(nodes)}


def snapshot(**changes):
    pr = dict(
        state="OPEN",
        isDraft=False,
        baseRefName="main",
        headRefOid=HEAD,
        headRepository={"nameWithOwner": REPO},
        author={"login": "ryusoh"},
        reviewDecision="APPROVED",
        labels=connection(),
        reviewRequests={"totalCount": 0},
        reviewThreads=connection({"isResolved": True}),
    )
    return {"data": {"repository": {"pullRequest": pr | changes}}}


def summary(user=CODEX, security=None, **code):
    review = dict(commit_sha=HEAD, status="completed", has_unresolved_findings=False)
    payload = {"code_review": review | code}
    if security is not None:
        payload["security_review"] = review | security
    return {
        "user": user,
        "body": "<!-- codex-pull-request-review-summary -->\n<!-- codex-review-state:v1 "
        + json.dumps(payload)
        + " -->",
    }


def run(monkeypatch, *responses, number="42"):
    cli = Mock(side_effect=[json.dumps(row).encode() for row in responses])
    monkeypatch.setattr(approval.subprocess, "check_output", cli)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("DEFAULT_BRANCH", "main")
    monkeypatch.setenv("PR_NUMBER", number)
    approval.main()
    assert cli.call_count == len(responses)
    return [c.args[0] for c in cli.call_args_list]


def test_clean_summary_approves_only_reviewed_commit(monkeypatch):
    reviews = [[dict(user={"id": ACTIONS_ID}, state="APPROVED", commit_id="old")]]
    comments = [[], [summary(security={"has_unresolved_findings": None, "has_any_findings": None})]]
    calls = run(monkeypatch, snapshot(), reviews, comments, reviews, comments, snapshot(), {})
    assert [c for c in calls if "--method" in c] == [calls[-1]]
    assert calls[-1][:5] == ["gh", "api", "--method", "POST", f"repos/{REPO}/pulls/42/reviews"]
    assert "event=APPROVE" in calls[-1] and f"commit_id={HEAD}" in calls[-1]
    assert "human sign-off" in calls[-1][-1]


@pytest.mark.parametrize(
    "comments",
    [
        [],
        [summary(), summary()],
        [summary(user=CODEX | {"id": 123})],
        [summary() | {"body": "<!-- codex-review-state:v1 {} -->"}],
        [summary() | {"body": summary()["body"].replace("v1 {", "v1 broken{")}],
        [summary(commit_sha="old")],
        [summary(status="running")],
        [summary(has_unresolved_findings=True)],
        [summary(security={"status": "running"})],
        [summary(security={"has_unresolved_findings": True})],
    ],
)
def test_unverified_summary(monkeypatch, comments):
    run(monkeypatch, snapshot(), [[]], [comments])


@pytest.mark.parametrize(
    "change",
    [
        dict(state="CLOSED"),
        dict(isDraft=True),
        dict(baseRefName="topic"),
        dict(headRepository={"nameWithOwner": "fork/anki"}),
        dict(author={"login": "github-actions"}),
        dict(author={"login": "github-actions[bot]"}),
        dict(labels=connection({"name": "Hold"})),
        dict(labels=connection(more=True)),
        dict(reviewRequests={"totalCount": 1}),
        dict(reviewDecision="CHANGES_REQUESTED"),
        dict(reviewDecision="REVIEW_REQUIRED"),
        dict(reviewThreads=connection(more=True)),
        dict(reviewThreads=connection({"isResolved": False})),
    ],
)
def test_ineligible(monkeypatch, change):
    pr = snapshot(**change)
    run(monkeypatch, pr, *([] if change.get("state") == "CLOSED" else [[[]], [[summary()]]]))


@pytest.mark.parametrize(
    "user,state",
    [
        (ACTIONS_ID, "APPROVED"),
        (ACTIONS_ID, "DISMISSED"),
        (1, "PENDING"),
        (1, "CHANGES_REQUESTED"),
    ],
)
def test_respect_review_decisions(monkeypatch, user, state):
    reviews = [[dict(user={"id": user}, state=state, commit_id=HEAD)]]
    run(monkeypatch, snapshot(), reviews, [[summary()]])


def test_races_and_partial_metadata(monkeypatch):
    clean = [[summary()]]
    run(monkeypatch, snapshot(), [[]], clean, [[]], [[]])
    run(monkeypatch, snapshot(), [[]], clean, [[]], clean, snapshot(headRefOid="next"))
    with pytest.raises(RuntimeError, match="Incomplete"):
        run(monkeypatch, {"errors": ["denied"]})


def test_schedule_visits_ready_prs_across_pages(monkeypatch):
    pages = [[dict(draft=True, number=1)], [dict(draft=False, number=2)]]
    calls = run(monkeypatch, pages, snapshot(state="CLOSED"), snapshot(state="CLOSED"), number="")
    assert "base=main" in calls[0][-1] and "--paginate" in calls[0]
    assert "number=2" in calls[2]


def test_workflow_uses_trusted_checkout():
    workflow = (
        Path(__file__).resolve().parents[1] / ".github/workflows/codex-approval.yml"
    ).read_text()
    assert "github.event.comment.user.id == 199175422" in workflow
    assert (
        "github.ref == format('refs/heads/{0}', github.event.repository.default_branch)" in workflow
    )
    assert "ref: refs/heads/${{ github.event.repository.default_branch }}" in workflow
    assert "persist-credentials: false" in workflow
    assert "pull-requests: write" in workflow and "contents: write" not in workflow
    assert "run: python3 tools/codex_approval.py" in workflow


def test_code_only_security_placeholder():
    inactive = dict(
        commit_sha=None, status=None, has_any_findings=None, has_unresolved_findings=None
    )
    comment = summary(security=inactive)
    assert approval.codex_review([comment], HEAD) is True
    marker = '\n<!-- codex-security-review:v1 {"status":"running"} -->'
    assert approval.codex_review([dict(comment, body=comment["body"] + marker)], HEAD) is False
    for update in (
        dict(status="running"),
        dict(status="failed"),
        dict(commit_sha="old"),
        dict(has_unresolved_findings=True),
    ):
        assert approval.codex_review([summary(security=inactive | update)], HEAD) is False


def test_reconcile_security_finding_without_dismissing_other_reviews(monkeypatch):
    pr = snapshot(reviewThreads=connection({"isResolved": False}))["data"]["repository"][
        "pullRequest"
    ]
    own = dict(
        id=17,
        state="APPROVED",
        user={"id": 41898282},
        commit_id=HEAD,
        body=approval.approval_body(HEAD),
    )
    reviews = [own, dict(own, id=18, user={"id": 42}), dict(own, id=19, body="Other workflow")]
    finding = summary(
        security=dict(commit_sha=HEAD, status="completed", has_unresolved_findings=True)
    )
    evidence = (reviews, [finding])
    api = Mock()
    monkeypatch.setattr(approval, "gh", api)
    monkeypatch.setattr(approval, "snapshot", Mock(return_value=pr))
    monkeypatch.setattr(approval, "review_data", Mock(return_value=evidence))
    approval.approve(REPO, 8)
    api.assert_called_once()
    assert api.call_args.args[:4] == (
        "api",
        "--method",
        "PUT",
        f"repos/{REPO}/pulls/8/reviews/17/dismissals",
    )
    assert approval.obsolete(reviews, HEAD, True) == []
    assert approval.obsolete(reviews, "new", True) == [17]
    api.reset_mock()
    monkeypatch.setattr(
        approval, "review_data", Mock(side_effect=[evidence, (reviews, [summary()])])
    )
    approval.approve(REPO, 8)
    api.assert_not_called()
