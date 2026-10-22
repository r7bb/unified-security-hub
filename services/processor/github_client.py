"""Minimal GitHub REST calls with urllib so the Lambda needs no extra packages."""

import json
import urllib.request

API = "https://api.github.com"


def _post(path: str, token: str, payload: dict) -> dict:
    req = urllib.request.Request(
        API + path, data=json.dumps(payload).encode(), method="POST",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "unified-security-hub"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read() or b"{}")


def post_commit_status(repo: str, sha: str, token: str, passed: bool, description: str,
                       target_url: str | None = None, context: str = "ush/sast") -> dict:
    body = {"state": "success" if passed else "failure", "description": description[:140], "context": context}
    if target_url:
        body["target_url"] = target_url
    return _post(f"/repos/{repo}/statuses/{sha}", token, body)


def post_pr_comment(repo: str, pr_number: int, token: str, body: str) -> dict:
    return _post(f"/repos/{repo}/issues/{pr_number}/comments", token, {"body": body})
