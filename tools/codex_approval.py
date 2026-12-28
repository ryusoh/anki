"""Record verified Codex summaries as commit-specific GitHub Actions reviews."""

from __future__ import annotations

import json
import os
import subprocess
from typing import Any

HOLD_LABELS = {"hold", "do not merge", "do-not-merge", "manual", "no-auto-merge", "coverage-exempt"}
Row = dict[str, Any]


def gh(*args: str) -> Any:
    return json.loads(subprocess.check_output(["gh", *args]))


def security_clear(payload: Row, body: str, head: str) -> bool:
    # A code-only summary can omit security or carry an all-null placeholder.
    inactive = {
        "commit_sha": None,
        "status": None,
        "has_any_findings": None,
        "has_unresolved_findings": None,
    }
    security = payload.get("security_review", inactive)
    if security == inactive:
        return "<!-- codex-security-review:" not in body
    if not isinstance(security, dict):
        return False
    return (
        security["commit_sha"] == head
        and security["status"] == "completed"
        and (
            security["has_unresolved_findings"] is False
            or (
                security["has_any_findings"] is None and security["has_unresolved_findings"] is None
            )
        )
    )


def codex_review(comments: list[Row], head: str) -> bool | None:
    """Return None for an absent summary and False for ambiguous or stale evidence."""
    summaries = []
    for row in comments:
        user = row.get("user") or {}
        body = row.get("body") or ""
        if (
            user.get("id") == 199175422
            and user.get("type") == "Bot"
            and user.get("login") == "chatgpt-codex-connector[bot]"
            and (
                "<!-- codex-pull-request-review-summary" in body
                or "<!-- codex-review-state:" in body
            )
        ):
            summaries.append(body)
    if not summaries:
        return None
    if len(summaries) != 1 or summaries[0].count("<!-- codex-review-state:") != 1:
        return False
    lines = summaries[0].splitlines()
    prefix = "<!-- codex-review-state:v1 "
    if (
        len(lines) < 2
        or lines[0] != "<!-- codex-pull-request-review-summary -->"
        or not lines[1].startswith(prefix)
        or not lines[1].endswith(" -->")
    ):
        return False
    try:
        payload = json.loads(lines[1][len(prefix) : -4])
        if not isinstance(payload, dict) or not security_clear(payload, summaries[0], head):
            return False
        review = payload["code_review"]
        return (
            review["commit_sha"] == head
            and review["status"] == "completed"
            and review["has_unresolved_findings"] is False
        )
    except (KeyError, TypeError, ValueError):
        return False


def review_data(repo: str, number: int) -> tuple[list[Row], list[Row]]:
    def collect(path: str) -> list[Row]:
        pages = gh("api", "--paginate", "--slurp", f"repos/{repo}/{path}?per_page=100")
        return [row for page in pages for row in page]

    return collect(f"pulls/{number}/reviews"), collect(f"issues/{number}/comments")


def review_blocked(reviews: list[Row], head: str) -> bool:
    decisions = {}
    for row in reviews:
        state = row["state"]
        if state == "PENDING":
            return True
        if state in {"CHANGES_REQUESTED", "DISMISSED", "APPROVED"}:
            user = row["user"]["id"]
            if user == 41898282 and row["commit_id"] == head:
                return True
            decisions[user] = state
    return "CHANGES_REQUESTED" in decisions.values()


QUERY = """
query($owner:String!, $name:String!, $number:Int!) {
  repository(owner:$owner,name:$name) {
    pullRequest(number:$number) {
      state isDraft baseRefName headRefOid headRepository { nameWithOwner }
      author { login } reviewDecision
      labels(first:100) { pageInfo { hasNextPage } nodes { name } }
      reviewRequests(first:1) { totalCount }
      reviewThreads(first:100) { pageInfo { hasNextPage } nodes { isResolved } }
    }
  }
}
"""


def snapshot(repo: str, number: int) -> Row:
    owner, name = repo.split("/")
    result = gh(
        "api",
        "graphql",
        "-f",
        f"query={QUERY}",
        "-f",
        f"owner={owner}",
        "-f",
        f"name={name}",
        "-F",
        f"number={number}",
    )
    if result.get("errors"):
        raise RuntimeError("Incomplete PR metadata")
    pr: Row = result["data"]["repository"]["pullRequest"]
    return pr


def eligible(repo: str, pr: Row) -> bool:
    labels = pr["labels"]
    threads = pr["reviewThreads"]
    return bool(
        pr["state"] == "OPEN"
        and not pr["isDraft"]
        and pr["baseRefName"] == os.environ["DEFAULT_BRANCH"]
        and pr["headRefOid"]
        and (pr["headRepository"] or {}).get("nameWithOwner") == repo
        and (pr["author"] or {}).get("login") not in (None, "github-actions", "github-actions[bot]")
        and pr["reviewDecision"] in (None, "APPROVED")
        and pr["reviewRequests"]["totalCount"] == 0
        and not labels["pageInfo"]["hasNextPage"]
        and not any(label["name"].casefold() in HOLD_LABELS for label in labels["nodes"])
        and not threads["pageInfo"]["hasNextPage"]
        and all(thread["isResolved"] is True for thread in threads["nodes"])
    )


def approval_body(head: str) -> str:
    return (
        f"Codex completed review of {head} with no unresolved findings. "
        "Automated approval. Any required human sign-off and merge checks still apply."
    )


def obsolete(reviews: list[Row], head: str, clean: bool) -> list[int]:
    return [
        row["id"]
        for row in reviews
        if row["state"] == "APPROVED"
        and (row.get("user") or {}).get("id") == 41898282
        and row.get("body") == approval_body(row["commit_id"])
        and (row["commit_id"] != head or not clean)
    ]


def approve(repo: str, number: int) -> None:
    pr = snapshot(repo, number)
    if pr["state"] != "OPEN":
        return
    head = pr["headRefOid"]
    reviews, comments = review_data(repo, number)
    clean = codex_review(comments, head) is True
    withdraw = obsolete(reviews, head, clean)
    # A new finding can open a thread that blocks approvals but still requires withdrawal.
    if not withdraw and (not clean or not eligible(repo, pr) or review_blocked(reviews, head)):
        return
    url = f"repos/{repo}/pulls/{number}"
    if review_data(repo, number) != (reviews, comments) or snapshot(repo, number) != pr:
        return
    if withdraw:
        for review_id in withdraw:
            gh(
                "api",
                "--method",
                "PUT",
                f"{url}/reviews/{review_id}/dismissals",
                "-f",
                "message=The clean Codex review no longer covers the current commit.",
            )
        return
    gh(
        "api",
        "--method",
        "POST",
        f"{url}/reviews",
        "-f",
        "event=APPROVE",
        "-f",
        f"commit_id={head}",
        "-f",
        f"body={approval_body(head)}",
    )
    print(f"Approved #{number} at {head}")


def main() -> None:
    repo = os.environ["GITHUB_REPOSITORY"]
    if number := os.environ.get("PR_NUMBER"):
        approve(repo, int(number))
        return
    pages = gh(
        "api",
        "--paginate",
        "--slurp",
        f"repos/{repo}/pulls?state=open&base={os.environ['DEFAULT_BRANCH']}&per_page=100",
    )
    for page in pages:
        for pr in page:
            approve(repo, pr["number"])


if __name__ == "__main__":
    main()
