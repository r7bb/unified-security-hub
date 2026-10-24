"""Threat tests: zip slip, zip bomb, symlinks (docs/THREAT_MODEL.md T2, T5)."""

import os
import stat
import tempfile
import zipfile
from pathlib import Path

import pytest

from ush_core.safe_zip import UnsafeArchiveError, ZipLimits, extract_zip, validate_zip


def _zip(members: dict[str, bytes], compression=zipfile.ZIP_DEFLATED) -> str:
    fd, path = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    with zipfile.ZipFile(path, "w", compression) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return path


def test_normal_archive_extracts():
    path = _zip({"app/main.py": b"print('hi')\n", "README.md": b"# demo\n"})
    with tempfile.TemporaryDirectory() as dest:
        assert extract_zip(path, dest) == 2
        assert Path(dest, "app/main.py").read_text() == "print('hi')\n"


@pytest.mark.parametrize("name", ["../evil.py", "a/../../evil.py", "/etc/passwd", "C:/win.ini", "..\\evil.py"])
def test_zip_slip_rejected(name):
    path = _zip({name: b"x"})
    with pytest.raises(UnsafeArchiveError):
        validate_zip(path)


def test_zip_bomb_ratio_rejected():
    path = _zip({"bomb.txt": b"0" * (5 * 1024 * 1024)})
    with pytest.raises(UnsafeArchiveError, match="ratio"):
        validate_zip(path)


def test_total_size_limit():
    path = _zip({f"f{i}.txt": os.urandom(2000) for i in range(5)}, zipfile.ZIP_STORED)
    with pytest.raises(UnsafeArchiveError, match="uncompressed"):
        validate_zip(path, ZipLimits(max_uncompressed_bytes=5000))


def test_file_count_limit():
    path = _zip({f"f{i}.txt": b"x" for i in range(11)})
    with pytest.raises(UnsafeArchiveError, match="entries"):
        validate_zip(path, ZipLimits(max_files=10))


def test_symlink_rejected():
    fd, path = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    with zipfile.ZipFile(path, "w") as zf:
        info = zipfile.ZipInfo("link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        validate_zip(path)


def test_not_a_zip():
    fd, path = tempfile.mkstemp(suffix=".zip")
    os.write(fd, b"not a zip")
    os.close(fd)
    with pytest.raises(UnsafeArchiveError):
        validate_zip(path)
