"""Fetch a PR commit as a zip. Runs on EC2 because SAST workers have no internet (D4)."""

import urllib.request

from ush_core.safe_zip import UnsafeArchiveError


def download_zipball(repo: str, sha: str, token: str, dest: str, max_bytes: int) -> None:
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/zipball/{sha}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "User-Agent": "unified-security-hub"},
    )
    written = 0
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as out:
        while chunk := resp.read(64 * 1024):
            written += len(chunk)
            if written > max_bytes:
                raise UnsafeArchiveError("repository archive is larger than the upload limit")
            out.write(chunk)
