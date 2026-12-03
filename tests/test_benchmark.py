"""B5 benchmark logic: answer key, matching, rescan and rate. No Docker; the scan itself is run by hand."""

import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

from ush_core.models import Finding, ScanType, Severity

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "benchmark" / "sast_benchmark.py"


def load_benchmark():
    spec = importlib.util.spec_from_file_location("sast_benchmark", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bench = load_benchmark()


def finding(file: str, line: int, rule: str = "ush.python.sql-injection", cwe: str = "CWE-89") -> Finding:
    return Finding(scan_type=ScanType.SAST, tool="semgrep", rule_id=rule, severity=Severity.HIGH, message="m",
                   file=file, line=line, snippet=f"line {line}", cwe=[cwe])


def seed(seed_id: str, file: str, line: int, in_scope: bool = True):
    return bench.Seed(id=seed_id, file=file, line=line, cwe="CWE-89", issue="x", in_rule_scope=in_scope)


def test_answer_key_matches_the_markers_in_the_seeded_app():
    expected = json.loads((ROOT / "benchmark" / "expected.json").read_text())
    seeds = bench.load_seeds(expected, ROOT / "benchmark" / "seeded_app")
    assert len(seeds) == len(expected["seeds"]) == 21
    assert len({s.id for s in seeds}) == len(seeds)
    assert any(not s.in_rule_scope for s in seeds), "out-of-scope seeds keep the rate honest"


def test_answer_key_without_a_marker_is_rejected(tmp_path):
    (tmp_path / "app.py").write_text("x = 1  # USH-SEED: one\n")
    key = {"seeds": [{"id": "one", "file": "app.py", "cwe": "CWE-89", "issue": "x", "in_rule_scope": True},
                     {"id": "two", "file": "app.py", "cwe": "CWE-89", "issue": "x", "in_rule_scope": True}]}
    with pytest.raises(ValueError, match="differ"):
        bench.load_seeds(key, tmp_path)


def test_a_marker_used_twice_is_rejected():
    with pytest.raises(ValueError, match="twice"):
        bench.marker_lines("a  # USH-SEED: one\nb  # USH-SEED: one\n")


def test_finding_within_one_line_of_its_seed_counts_and_other_files_do_not():
    seeds = [seed("a", "app.py", 10), seed("b", "routes.js", 10)]
    detected, extras = bench.match(seeds, [finding("app.py", 11), finding("other.py", 10), finding("app.py", 20)])
    assert detected == {"a": ["ush.python.sql-injection"], "b": []}
    assert [(f.file, f.line) for f in extras] == [("other.py", 10), ("app.py", 20)]


def test_each_finding_scores_only_its_nearest_seed():
    seeds = [seed("a", "app.py", 10), seed("b", "app.py", 12)]
    detected, _ = bench.match(seeds, [finding("app.py", 11), finding("app.py", 12)])
    assert detected["b"] == ["ush.python.sql-injection"]
    assert len(detected["a"]) + len(detected["b"]) == 2


def test_matching_ignores_the_rule_name():
    detected, _ = bench.match([seed("a", "app.py", 5)], [finding("app.py", 5, rule="ush.python.unsafe-eval")])
    assert detected["a"] == ["ush.python.unsafe-eval"]


def test_a_finding_of_another_weakness_does_not_score_the_seed():
    """A different issue on the seeded line must not count as finding the seeded one (Allen's review of #34)."""
    detected, extras = bench.match([seed("a", "app.py", 5)], [finding("app.py", 5, rule="ush.python.weak-hash",
                                                                         cwe="CWE-328")])
    assert detected["a"] == []
    assert [(f.file, f.line) for f in extras] == [("app.py", 5)]


def test_rescan_of_the_same_findings_has_no_new_and_a_changed_one_does():
    first = [finding("app.py", 5), finding("app.py", 9)]
    assert bench.rescan_new(first, list(first)) == 0
    assert bench.rescan_new(first, [*first, finding("app.py", 30, rule="ush.python.unsafe-yaml")]) == 1


def test_rate_threshold_and_rescan_decide_pass():
    seeds = [seed("a", "app.py", 1), seed("b", "app.py", 5), seed("c", "app.py", 9, in_scope=False)]
    detected = {"a": ["r"], "b": ["r"], "c": []}
    passed = bench.summarize(seeds, detected, [], 0, {"reports": []}, "img", 0.6)
    assert passed["detection_rate"] == 0.667 and passed["passed"]
    assert passed["in_rule_scope"]["rate"] == 1.0 and passed["out_of_rule_scope"]["rate"] == 0.0
    assert not bench.summarize(seeds, detected, [], 0, {"reports": []}, "img", 0.7)["passed"]
    assert not bench.summarize(seeds, detected, [], 1, {"reports": []}, "img", 0.6)["passed"]


def test_zip_renders_templates_and_commits_no_secret_shaped_value(tmp_path):
    root = ROOT / "benchmark" / "seeded_app"
    values = bench.synthetic_secrets()
    archive = tmp_path / "source.zip"
    bench.build_zip(root, values, archive)
    with zipfile.ZipFile(archive) as z:
        names = set(z.namelist())
        settings = z.read("settings.py").decode()
    assert "settings.py" in names and not any(n.endswith(".tmpl") for n in names)
    assert values["github_token"] in settings and "{" not in settings.split("GITHUB_TOKEN")[1].split("\n")[0]
    committed = "".join(p.read_text() for p in root.rglob("*") if p.is_file())
    assert all(value not in committed for value in values.values())
