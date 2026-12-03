#!/usr/bin/env python3
"""B5 benchmark: run the real SAST image on seeded code and report the detection rate.

    docker build -f workers/sast/Dockerfile -t ush-sast:bench .
    python benchmark/sast_benchmark.py --image ush-sast:bench --out benchmark/results.json

The image runs exactly as in tests/test_sast_image.py: read-only, no network, no capabilities, only /scratch
writable, through the trusted harness that swaps S3 for a local zip. Submitted code is scanned, never run.

A seed counts as detected when any finding names its file and a line within LINE_TOLERANCE of its USH-SEED marker.
Matching ignores rule ids, so a rule written for one issue cannot score another by name. The source is then scanned
again; the lifecycle diff must show zero NEW findings. Exit code 0 only if the rate is at least --min-rate and the
rescan has no NEW findings.
"""

import argparse
import base64
import hashlib
import json
import subprocess
import sys
import tempfile
import zipfile
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

from ush_core.fingerprint import fingerprint  # noqa: E402
from ush_core.lifecycle import Status, diff  # noqa: E402
from ush_core.models import Finding  # noqa: E402
from ush_core.normalize import parse_envelope  # noqa: E402

BENCH = Path(__file__).resolve().parent
SEEDED = BENCH / "seeded_app"
MARKER = "USH-SEED:"
LINE_TOLERANCE = 1
TEMPLATE_SUFFIX = ".tmpl"
SCAN_TIMEOUT_SECONDS = 300
DEFAULT_MIN_RATE = 0.70


@dataclass(frozen=True)
class Seed:
    id: str
    file: str
    line: int
    cwe: str
    issue: str
    in_rule_scope: bool


def source_path(root: Path, file: str) -> Path:
    """The seeded file, or its template when the scanned file is rendered at run time."""
    plain = root / file
    return plain if plain.exists() else root / f"{file}{TEMPLATE_SUFFIX}"


def marker_lines(text: str) -> dict[str, int]:
    """Map each USH-SEED id to its 1-based line. A repeated id is an error."""
    lines: dict[str, int] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        if MARKER not in line:
            continue
        seed_id = line.split(MARKER, 1)[1].strip().split()[0]
        if seed_id in lines:
            raise ValueError(f"seed {seed_id} is marked twice")
        lines[seed_id] = number
    return lines


def load_seeds(expected: dict, root: Path) -> list[Seed]:
    """Join the answer key with the markers. Every key entry needs a marker and every marker a key entry."""
    entries = expected["seeds"]
    files = {entry["file"] for entry in entries}
    marked: dict[tuple[str, str], int] = {}
    for file in files:
        for seed_id, line in marker_lines(source_path(root, file).read_text()).items():
            marked[(file, seed_id)] = line
    keyed = {(entry["file"], entry["id"]) for entry in entries}
    if keyed != set(marked):
        raise ValueError(f"answer key and markers differ: {sorted(keyed ^ set(marked))}")
    return [Seed(id=e["id"], file=e["file"], line=marked[(e["file"], e["id"])], cwe=e["cwe"], issue=e["issue"],
                 in_rule_scope=bool(e["in_rule_scope"])) for e in entries]


def synthetic_secrets() -> dict[str, str]:
    """Secret-shaped values derived from a fixed phrase. They were never issued, so they unlock nothing."""
    digest = hashlib.sha256(b"USH B5 synthetic benchmark value, never an issued credential").digest()
    return {
        "github_token": "ghp_" + digest.hex()[:36],
        "aws_access_key_id": "AKIA" + base64.b32encode(digest).decode()[:16],
    }


def build_zip(root: Path, values: dict[str, str], dest: Path) -> None:
    """Zip the seeded app, rendering templates so no secret-shaped string lives in the repository."""
    with zipfile.ZipFile(dest, "w") as archive:
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            name = path.relative_to(root).as_posix()
            if name.endswith(TEMPLATE_SUFFIX):
                archive.writestr(name.removesuffix(TEMPLATE_SUFFIX), path.read_text().format(**values))
            else:
                archive.write(path, name)


def run_scan(image: str, archive: Path) -> dict:
    """Run the worker image once on the archive and return its envelope."""
    result = subprocess.run([
        "docker", "run", "--rm", "--read-only", "--network", "none", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "--tmpfs", "/scratch:rw,noexec,nosuid,size=512m,uid=10001,gid=10001",
        "--mount", f"type=bind,src={archive},dst=/fixture/source.zip,readonly",
        "--mount", f"type=bind,src={ROOT / 'tests/sast_image_harness.py'},dst=/harness.py,readonly",
        "--entrypoint", "python", image, "/harness.py",
    ], capture_output=True, text=True, timeout=SCAN_TIMEOUT_SECONDS)
    if result.returncode != 0:
        # Scanner output can echo submitted code, so report only the exit code.
        raise RuntimeError(f"the SAST container exited {result.returncode}")
    envelope = json.loads(result.stdout)
    if "error" in envelope:
        raise RuntimeError(f"the scan reported an error: {envelope['error']}")
    return envelope


def match(seeds: list[Seed], findings: list[Finding]) -> tuple[dict[str, list[str]], list[Finding]]:
    """Give each finding to the nearest seed in its file, within the tolerance and with the seed's CWE.

    The CWE must match so that a different issue on a seeded line does not count as finding the seeded one. Rule names
    are still ignored. Returns rules per seed and the findings that matched no seed.
    """
    detected: dict[str, list[str]] = {seed.id: [] for seed in seeds}
    extras: list[Finding] = []
    for finding in findings:
        candidates = [s for s in seeds if s.file == finding.file and finding.line is not None
                      and abs(s.line - finding.line) <= LINE_TOLERANCE and s.cwe in finding.cwe]
        if not candidates:
            extras.append(finding)
            continue
        nearest = min(candidates, key=lambda s: abs(s.line - (finding.line or 0)))
        detected[nearest.id].append(finding.rule_id)
    return detected, extras


def rescan_new(first: list[Finding], second: list[Finding]) -> int:
    """NEW findings on the second scan of unchanged code, through the same lifecycle diff the processor uses."""
    baseline = diff({}, {fingerprint(f) for f in first})
    statuses = diff(baseline, {fingerprint(f) for f in second})
    return sum(1 for status in statuses.values() if status == Status.NEW)


def rate(seeds: list[Seed], detected: dict[str, list[str]]) -> float:
    return sum(1 for s in seeds if detected[s.id]) / len(seeds) if seeds else 0.0


def summarize(seeds: list[Seed], detected: dict[str, list[str]], extras: list[Finding], new_on_rescan: int,
              envelope: dict, image: str, min_rate: float) -> dict:
    in_scope = [s for s in seeds if s.in_rule_scope]
    out_scope = [s for s in seeds if not s.in_rule_scope]
    overall = rate(seeds, detected)
    return {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "image": image,
        "tools": {r["tool"]: r.get("tool_version") for r in envelope.get("reports", [])},
        "seeds": len(seeds),
        "detected": sum(1 for s in seeds if detected[s.id]),
        "detection_rate": round(overall, 3),
        "in_rule_scope": {"seeds": len(in_scope), "rate": round(rate(in_scope, detected), 3)},
        "out_of_rule_scope": {"seeds": len(out_scope), "rate": round(rate(out_scope, detected), 3)},
        "findings_not_matching_a_seed": dict(Counter(f.rule_id for f in extras)),
        "new_on_rescan": new_on_rescan,
        "min_rate": min_rate,
        "passed": overall >= min_rate and new_on_rescan == 0,
        "per_seed": [{**asdict(s), "detected": bool(detected[s.id]), "rules": sorted(set(detected[s.id]))}
                     for s in seeds],
    }


def report(summary: dict) -> str:
    rows = [f"{'detected' if s['detected'] else 'missed  '}  {s['id']:<22} {s['cwe']:<8} "
            f"{'in scope' if s['in_rule_scope'] else 'out of scope'}" for s in summary["per_seed"]]
    return "\n".join([
        *rows,
        f"detection rate {summary['detected']}/{summary['seeds']} = {summary['detection_rate']:.0%} "
        f"(in rule scope {summary['in_rule_scope']['rate']:.0%}, out of scope {summary['out_of_rule_scope']['rate']:.0%})",
        f"findings not matching a seed: {sum(summary['findings_not_matching_a_seed'].values())}",
        f"NEW on rescan of unchanged code: {summary['new_on_rescan']}",
        "PASS" if summary["passed"] else "FAIL",
    ])


def main() -> int:
    parser = argparse.ArgumentParser(description="B5 benchmark: detection rate of the real SAST image on seeded code")
    parser.add_argument("--image", default="ush-sast:bench", help="SAST worker image (default: ush-sast:bench)")
    parser.add_argument("--min-rate", type=float, default=DEFAULT_MIN_RATE)
    parser.add_argument("--out", type=Path, help="write the full results as JSON")
    args = parser.parse_args()

    seeds = load_seeds(json.loads((BENCH / "expected.json").read_text()), SEEDED)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "source.zip"
        build_zip(SEEDED, synthetic_secrets(), archive)
        envelope = run_scan(args.image, archive)
        first = parse_envelope(envelope)
        second = parse_envelope(run_scan(args.image, archive))
    detected, extras = match(seeds, first)
    summary = summarize(seeds, detected, extras, rescan_new(first, second), envelope, args.image, args.min_rate)
    print(report(summary))
    if args.out:
        args.out.write_text(json.dumps(summary, indent=2) + "\n")
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
