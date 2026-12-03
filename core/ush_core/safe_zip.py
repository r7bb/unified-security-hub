"""Safe handling of uploaded source zips (STRIDE: Tampering, Denial of service).

Two layers:
  validate_zip()  checks the central directory only. Cheap. The webhook Lambda
                  runs it before storing a pull request's zip (the API does
                  not download uploads, D27).
  extract_zip()   validates again, then streams every member with byte counting
                  so a lying header cannot sneak a zip bomb past the limits.
                  Run it in the SAST worker.

Submitted code is never executed. Symlinks, absolute paths, ../ paths and
encrypted members are rejected outright.
"""

import os
import shutil
import stat
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

_CHUNK = 64 * 1024


class UnsafeArchiveError(ValueError):
    """Raised when an archive breaks a safety rule. The message is safe to show users."""


@dataclass(frozen=True)
class ZipLimits:
    max_compressed_bytes: int = 50 * 1024 * 1024
    max_uncompressed_bytes: int = 500 * 1024 * 1024
    max_member_bytes: int = 50 * 1024 * 1024
    max_files: int = 20_000
    max_ratio: float = 100.0


DEFAULT_LIMITS = ZipLimits()


def _check_name(name: str) -> None:
    if not name or "\x00" in name:
        raise UnsafeArchiveError("empty or null byte in member name")
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or (len(normalized) > 1 and normalized[1] == ":"):
        raise UnsafeArchiveError(f"absolute path in archive: {name!r}")
    if ".." in PurePosixPath(normalized).parts:
        raise UnsafeArchiveError(f"path traversal in archive: {name!r}")


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    return stat.S_ISLNK(info.external_attr >> 16)


def validate_zip(path: str | os.PathLike, limits: ZipLimits = DEFAULT_LIMITS) -> list[zipfile.ZipInfo]:
    """Return the member list if the archive passes every header check."""
    size = os.path.getsize(path)
    if size > limits.max_compressed_bytes:
        raise UnsafeArchiveError(f"archive is {size} bytes, limit is {limits.max_compressed_bytes}")
    try:
        with zipfile.ZipFile(path) as zf:
            infos = zf.infolist()
    except zipfile.BadZipFile as exc:
        raise UnsafeArchiveError("not a valid zip file") from exc

    if len(infos) > limits.max_files:
        raise UnsafeArchiveError(f"archive has {len(infos)} entries, limit is {limits.max_files}")

    total = 0
    for info in infos:
        _check_name(info.filename)
        if _is_symlink(info):
            raise UnsafeArchiveError(f"symlink in archive: {info.filename!r}")
        if info.flag_bits & 0x1:
            raise UnsafeArchiveError(f"encrypted member: {info.filename!r}")
        if info.file_size > limits.max_member_bytes:
            raise UnsafeArchiveError(f"member too large: {info.filename!r}")
        if info.file_size and info.compress_size == 0:
            raise UnsafeArchiveError(f"suspicious compression on {info.filename!r}")
        if info.compress_size and info.file_size / info.compress_size > limits.max_ratio:
            raise UnsafeArchiveError(f"compression ratio too high on {info.filename!r}")
        total += info.file_size
        if total > limits.max_uncompressed_bytes:
            raise UnsafeArchiveError("archive expands past the uncompressed size limit")
    return infos


def extract_zip(path: str | os.PathLike, dest: str | os.PathLike,
                limits: ZipLimits = DEFAULT_LIMITS) -> int:
    """Extract into dest with streaming limits. Returns the number of files written."""
    infos = validate_zip(path, limits)
    root = Path(dest).resolve()
    root.mkdir(parents=True, exist_ok=True)
    written_total = 0
    files = 0

    with zipfile.ZipFile(path) as zf:
        for info in infos:
            target = (root / info.filename.replace("\\", "/")).resolve()
            if target != root and root not in target.parents:
                raise UnsafeArchiveError(f"member escapes destination: {info.filename!r}")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            with zf.open(info) as src, open(target, "wb") as out:
                while chunk := src.read(_CHUNK):
                    written += len(chunk)
                    written_total += len(chunk)
                    if written > info.file_size or written > limits.max_member_bytes:
                        raise UnsafeArchiveError(f"member expands past its declared size: {info.filename!r}")
                    if written_total > limits.max_uncompressed_bytes:
                        raise UnsafeArchiveError("archive expands past the uncompressed size limit")
                    out.write(chunk)
            files += 1
    return files


def safe_extract_or_clean(path, dest, limits: ZipLimits = DEFAULT_LIMITS) -> int:
    """Extract, and wipe dest if anything goes wrong so no partial tree is scanned."""
    try:
        return extract_zip(path, dest, limits)
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise
