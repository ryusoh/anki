"""Test the trust boundary between PR CI and the default-branch writer."""

import base64
import json
from pathlib import Path
from typing import Any

import artifact_metrics as metrics
import auto_artifacts as auto
import pytest

HEAD = "a" * 40
BASE = "b" * 40
PR = {
    "number": 42,
    "state": "open",
    "head": {"sha": HEAD, "repo": {"full_name": auto.REPO}},
    "base": {"sha": BASE},
}
TOKEN = "never-publish"
CODEX = {"id": 199175422, "login": "chatgpt-codex-connector[bot]"}


def test_workflow() -> None:
    workflows = Path(__file__).resolve().parents[1] / ".github/workflows"
    workflow = (workflows / "pr-artifacts.yml").read_text()
    assert "PR review evidence signal" in workflow
    assert "workflow_run:" in workflow and "issue_comment:" in workflow
    assert "ref: refs/heads/main" in workflow
    assert "persist-credentials: false" in workflow
    assert "pull-requests: write" in workflow and workflow.count(": write") == 1
    assert "run: python3 tools/auto_artifacts.py" in workflow
    assert "download-artifact" not in workflow and "github.event.pull_request.head" not in workflow
    relay = (workflows / "pr-artifact-review.yml").read_text()
    assert "pull_request_review:" in relay and "permissions: {}" in relay
    assert "checkout" not in relay
    ci = (workflows / "ci.yml").read_text()
    assert "COVERAGE_SUMMARY_DIR: coverage/js" in ci
    assert "python3 tools/artifact_metrics.py" in ci
    assert "pr-metrics-v1-" in ci


def test_metrics(tmp_path: Path) -> None:
    (tmp_path / "js").mkdir()
    (tmp_path / "js/coverage-summary.json").write_text(
        json.dumps({"total": {"lines": {"covered": 24, "total": 25}}})
    )
    (tmp_path / "py.json").write_text(
        json.dumps({"totals": {"covered_lines": 0, "num_statements": 0}})
    )
    assert metrics.metrics(tmp_path) == "9600_na"
    with pytest.raises(ValueError):
        metrics.basis_points(26, 25)


@pytest.fixture
def endpoints(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    marker = {
        "code_review": {"status": "completed", "commit_sha": HEAD, "has_any_findings": False},
        "security_review": {"commit_sha": HEAD, "has_unresolved_findings": True},
    }
    comment = {"user": CODEX, "body": f"<!-- codex-review-state:v1 {json.dumps(marker)} -->"}
    content = base64.b64encode(
        f"--bg-color: #05070d; --text-color: #ffffff; --primary-color: #123456; {TOKEN}".encode()
    ).decode()
    db: dict[str, Any] = {
        "pulls?per_page=100&page=1": [{**PR, "head": {"repo": None}}, PR],
        "pulls/42": PR,
        "pulls/42/files?per_page=100&page=1": [
            {"filename": f"js/{TOKEN}.js", "previous_filename": "review_heatmap/x.py"},
            {"filename": "AGENTS.md"},
            {"filename": "tests/a.py"},
            {"filename": "doc.md"},
            {"filename": "unclassified"},
        ],
        "pulls/42/reviews?per_page=100&page=1": [
            {"state": "APPROVED", "commit_id": HEAD},
            {"state": "CHANGES_REQUESTED", "commit_id": BASE},
        ],
        "issues/42/comments?per_page=100&page=1": [
            comment,
            {"user": CODEX, "body": TOKEN},
            {"user": {"id": 1}, "body": comment["body"]},
        ],
        f"pulls/42/artifacts?commit_oid={HEAD}": [],
        f"contents/{auto.THEME}?ref={BASE}": {"content": content},
        f"contents/{auto.THEME}?ref={HEAD}": {"content": content},
        f"actions/workflows/ci.yml/runs?event=pull_request&head_sha={HEAD}&per_page=1": {
            "workflow_runs": [
                {
                    "id": 19,
                    "run_attempt": 2,
                    "conclusion": "success",
                    "head_repository": {"full_name": auto.REPO},
                }
            ]
        },
        "actions/runs/19/artifacts?per_page=100": {
            "artifacts": [{"name": f"pr-metrics-v1-42-{BASE}-2-9700_na", "expired": False}]
        },
        "writes": {},
    }

    def fake(*args: str) -> str:
        assert args[:2] == ("gh", "api")
        path = args[2].removeprefix(auto.ROOT + "/")
        if len(args) == 3:
            return json.dumps(db[path])
        assert path.startswith("pulls/42/artifacts/automatic-")
        assert args[3:5] == ("-X", "PUT")
        assert f"commit_oid={HEAD}" in args
        assert TOKEN not in args[-1]
        assert HEAD in args[-1]
        if db.get("error") == path:
            raise OSError(TOKEN)
        db["writes"][path.split("/")[-1]] = args[-1][5:]
        return "{}"

    monkeypatch.setattr(auto, "run", fake)
    monkeypatch.setattr(
        auto,
        "snapshot",
        lambda url, sha, *, merged: {"statusCheckRollup": [{"state": "SUCCESS", "name": TOKEN}]},
    )
    return db


def test_all_and_repeat(endpoints: dict[str, Any]) -> None:
    auto.main()
    sent = endpoints["writes"]
    assert "97%" in sent["automatic-verification"]
    assert set(sent) == {
        "automatic-verification",
        "automatic-architecture",
        "automatic-review",
        "automatic-visual",
    }
    assert "#05070d" in sent["automatic-visual"]
    assert "Interface" in sent["automatic-architecture"]
    assert "APPROVED" in sent["automatic-review"]
    assert "CHANGES_REQUESTED" not in sent["automatic-review"]
    assert "unresolved findings" in sent["automatic-review"]
    endpoints[f"pulls/42/artifacts?commit_oid={HEAD}"] = [
        {"creator": {"login": auto.BOT}, "body": body, "name": name, "commit_oid": HEAD}
        for name, body in sent.items()
    ]
    sent.clear()
    auto.main()
    assert not sent
    endpoints[f"pulls/42/artifacts?commit_oid={HEAD}"][0]["creator"] = None
    auto.main()
    assert len(sent) == 1


def test_stale(endpoints: dict[str, Any]) -> None:
    endpoints["pulls/42"] = {**PR, "head": {"sha": BASE}}
    auto.main()
    assert not endpoints["writes"]


def test_retry(endpoints: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    endpoints["error"] = "pulls/42/artifacts/automatic-architecture"
    endpoints[f"contents/{auto.THEME}?ref={HEAD}"] = {}
    endpoints["issues/42/comments?per_page=100&page=1"] = [{}]
    endpoints["actions/runs/19/artifacts?per_page=100"]["artifacts"][0][
        "name"
    ] = f"pr-metrics-v1-42-{BASE}-2-99999_na"
    auto.main()
    assert list(endpoints["writes"]) == ["automatic-verification"]
    output = capsys.readouterr().out
    assert output.count("::warning::") == 4 and TOKEN not in output


def test_early_event(endpoints: dict[str, Any]) -> None:
    endpoints["actions/runs/19/artifacts?per_page=100"]["artifacts"][0][
        "name"
    ] = f"pr-metrics-v1-42-{BASE}-1-9800_na"
    endpoints["pulls/42/files?per_page=100&page=1"] = [{"filename": "README.md"}]
    endpoints["pulls/42/reviews?per_page=100&page=1"] = []
    auto.main()
    assert "pending" in endpoints["writes"]["automatic-verification"]
    assert len(endpoints["writes"]) == 3


def test_unsafe_palette(endpoints: dict[str, Any]) -> None:
    css = '--bg-color: #05070d; --text-color: #ffffff; --primary-color: #123456<script>;'
    endpoints[f"contents/{auto.THEME}?ref={HEAD}"] = {
        "content": base64.b64encode(css.encode()).decode()
    }
    auto.main()
    assert "automatic-visual" not in endpoints["writes"]
    assert len(endpoints["writes"]) == 3


def test_classify() -> None:
    assert auto.classify("graph/generate.py") == "Pipeline"
    assert auto.classify("review_heatmap/tests/data.py") == "Tests"
    assert auto.classify("review_heatmap/__init__.py") == "Addon"


def test_merge_push(endpoints: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    sha = "c" * 40
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    monkeypatch.setenv("GITHUB_SHA", sha)
    merged = {
        **PR,
        "state": "closed",
        "merged_at": "now",
        "merge_commit_sha": sha,
        "base": {"ref": "main", "sha": BASE},
    }
    endpoints[f"commits/{sha}/pulls?per_page=100&page=1"] = [
        PR,
        {**merged, "merged_at": None},
        {**merged, "merge_commit_sha": HEAD},
        {**merged, "base": {"ref": "other"}},
        merged,
    ]
    calls = []

    def snapshot(url: str, head: str, *, merged: bool) -> dict[str, Any]:
        calls.append((head, merged))
        return {"statusCheckRollup": []}

    monkeypatch.setattr(auto, "snapshot", snapshot)
    endpoints["pulls/42"] = {**merged, "merge_commit_sha": BASE}
    auto.main()
    assert not endpoints["writes"]
    endpoints["pulls/42"] = merged
    auto.main()
    assert calls == [(HEAD, True), (HEAD, True)]
    assert len(endpoints["writes"]) == 4
