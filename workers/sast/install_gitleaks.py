"""Build-time installation of the pinned Gitleaks binary, verified against release SHA256 values."""

import hashlib
import io
import platform
import tarfile
import urllib.request
from pathlib import Path

VERSION = "8.30.1"
RELEASES = {
    "x86_64": ("x64", "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"),
    "aarch64": ("arm64", "e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080"),
}


def main() -> None:
    arch, checksum = RELEASES[platform.machine()]
    url = f"https://github.com/gitleaks/gitleaks/releases/download/v{VERSION}/gitleaks_{VERSION}_linux_{arch}.tar.gz"
    with urllib.request.urlopen(url, timeout=60) as response:
        archive = response.read(50 * 1024 * 1024 + 1)
    if len(archive) > 50 * 1024 * 1024 or hashlib.sha256(archive).hexdigest() != checksum:
        raise ValueError("Gitleaks release checksum mismatch")
    # Extract only the expected regular file, never paths or links from the archive.
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as bundle:
        member = bundle.getmember("gitleaks")
        if not member.isfile() or member.size > 100 * 1024 * 1024:
            raise ValueError("unexpected Gitleaks binary")
        binary = bundle.extractfile(member)
        assert binary is not None
        path = Path("/usr/local/bin/gitleaks")
        path.write_bytes(binary.read())
        path.chmod(0o755)


if __name__ == "__main__":
    main()
