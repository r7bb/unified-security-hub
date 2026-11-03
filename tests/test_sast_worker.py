"""B1 worker lifecycle: hostile archives, deadlines and first-writer-wins reports, without live AWS."""

import importlib.util
import io
import json
import signal
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from ush_core.fingerprint import fingerprint
from ush_core.normalize import parse_envelope

JOB_ID = "3c2b1a0f-9e8d-4c7b-8a69-5f4e3d2c1b0a"
BUCKET = "ush-artifacts"
SOURCE = f"uploads/{JOB_ID}/source.zip"
REPORT = f"reports/{JOB_ID}/sast.raw.json"
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def worker(monkeypatch, tmp_path):
    with mock_aws():
        for key, value in {"AWS_DEFAULT_REGION": "us-east-1", "AWS_ACCESS_KEY_ID": "testing",
                           "AWS_SECRET_ACCESS_KEY": "testing", "JOB_ID": JOB_ID, "BUCKET": BUCKET,
                           "SOURCE_KEY": SOURCE, "REPORT_KEY": REPORT, "SCAN_TIMEOUT_SECONDS": "600"}.items():
            monkeypatch.setenv(key, value)
        boto3.client("s3").create_bucket(Bucket=BUCKET)
        spec = importlib.util.spec_from_file_location("sast_worker", ROOT / "workers/sast/entrypoint.py")
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, spec.name, module)
        spec.loader.exec_module(module)
        monkeypatch.setattr(module, "SCRATCH", str(tmp_path))
        yield module


def source(worker, name="app.py", contents="raise RuntimeError('submitted code must never execute')"):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, contents)
    worker.s3.put_object(Bucket=BUCKET, Key=SOURCE, Body=buffer.getvalue())


def report(worker):
    return json.loads(worker.s3.get_object(Bucket=BUCKET, Key=REPORT)["Body"].read())


def adapters(worker, monkeypatch):
    sample = json.loads((ROOT / "tests/fixtures/semgrep.json").read_text())
    monkeypatch.setattr(worker, "run_semgrep", lambda src: {"tool": "semgrep", "output": sample})
    monkeypatch.setattr(worker, "run_gitleaks", lambda src: {"tool": "gitleaks", "output": []})


def test_safe_source_yields_a_processor_readable_envelope_without_executing_source(worker, monkeypatch):
    source(worker)
    adapters(worker, monkeypatch)
    assert worker.main() is None
    envelope = report(worker)
    assert envelope["job_id"] == JOB_ID and envelope["scan_type"] == "sast"
    assert "error" not in envelope
    assert len(parse_envelope(envelope)) == 1


def test_hostile_archive_is_rejected_before_scanners_and_its_name_is_not_disclosed(worker, monkeypatch):
    source(worker, "../private-credential")
    monkeypatch.setattr(worker, "run_semgrep", lambda src: pytest.fail("unsafe source reached scanner"))
    worker.main()
    envelope = report(worker)
    assert envelope["error"] == "Source archive failed safety validation"
    assert "private-credential" not in json.dumps(envelope)
    assert not (Path(worker.SCRATCH) / "src").exists()


def test_scanner_failure_does_not_disclose_output_or_exception_text(worker, monkeypatch):
    source(worker)

    def broken(src):
        raise ValueError("private-credential in scanner output")

    monkeypatch.setattr(worker, "run_semgrep", broken)
    worker.main()
    envelope = report(worker)
    assert envelope["error"] == "SAST worker could not complete the scan"
    assert envelope["reports"] == []
    assert "private-credential" not in json.dumps(envelope)


def test_deadline_interrupts_the_scan_and_writes_error_then_restores_signal_handler(worker, monkeypatch):
    monkeypatch.setenv("SCAN_TIMEOUT_SECONDS", "1")
    previous = signal.getsignal(signal.SIGALRM)
    monkeypatch.setattr(worker, "scan_source", lambda bucket, key: time.sleep(20))
    worker.main()
    assert report(worker)["error"] == "SAST scan exceeded its time limit"
    assert signal.getsignal(signal.SIGALRM) == previous
    assert signal.getitimer(signal.ITIMER_REAL)[0] == 0


@pytest.mark.parametrize("seconds", ["0", "-1", "bad"])
def test_invalid_timeout_writes_error_without_scanning(worker, monkeypatch, seconds):
    monkeypatch.setenv("SCAN_TIMEOUT_SECONDS", seconds)
    monkeypatch.setattr(worker, "scan_source", lambda *args: pytest.fail("invalid timeout reached scanner"))
    worker.main()
    assert report(worker)["error"] == "SAST worker could not complete the scan"


def test_worker_cannot_replace_a_reaper_report(worker, monkeypatch):
    source(worker)
    adapters(worker, monkeypatch)
    original = b'{"error":"reaper ended this scan"}'
    worker.s3.put_object(Bucket=BUCKET, Key=REPORT, Body=original)
    worker.main()
    assert worker.s3.get_object(Bucket=BUCKET, Key=REPORT)["Body"].read() == original


def test_duplicate_worker_delivery_preserves_the_first_report(worker, monkeypatch):
    source(worker)
    adapters(worker, monkeypatch)
    worker.main()
    first = report(worker)
    worker.main()
    assert report(worker) == first


@pytest.mark.parametrize("conflicts", [1, 3])
def test_conditional_write_conflicts_are_retried_with_the_same_body_and_a_bound(worker, monkeypatch, conflicts):
    put = worker.s3.put_object
    attempts = []

    def conflict(**kwargs):
        attempts.append(kwargs)
        if len(attempts) <= conflicts:
            raise ClientError({"Error": {"Code": "ConditionalRequestConflict"}}, "PutObject")
        return put(**kwargs)

    monkeypatch.setattr(worker.s3, "put_object", conflict)
    envelope = {"job_id": JOB_ID, "error": "fixture"}
    if conflicts == 3:
        with pytest.raises(ClientError):
            worker.write_report(BUCKET, REPORT, envelope)
        assert len(attempts) == 3
    else:
        worker.write_report(BUCKET, REPORT, envelope)
        assert len(attempts) == 2
        assert report(worker) == envelope
    assert all(a["IfNoneMatch"] == "*" and a["Body"] == attempts[0]["Body"] for a in attempts)


def test_storage_permission_failure_is_not_swallowed_or_retried(worker, monkeypatch):
    attempts = []

    def denied(**kwargs):
        attempts.append(kwargs)
        raise ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject")

    monkeypatch.setattr(worker.s3, "put_object", denied)
    with pytest.raises(ClientError):
        worker.write_report(BUCKET, REPORT, {"job_id": JOB_ID})
    assert len(attempts) == 1


def test_failed_scanner_exit_is_not_treated_as_an_empty_clean_report(worker):
    with pytest.raises(subprocess.CalledProcessError):
        worker.run_command([sys.executable, "-c", "raise SystemExit(2)"])


def test_timeout_kills_scanner_descendants(worker, monkeypatch):
    marker = Path(worker.SCRATCH) / "child.pid"
    # This trusted fixture program is the scanner, never the submitted source.
    program = ("import subprocess,sys,time,pathlib; "
               "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(20)']); "
               "pathlib.Path(sys.argv[1]).write_text(str(p.pid)); time.sleep(20)")
    monkeypatch.setenv("SCAN_TIMEOUT_SECONDS", "1")
    monkeypatch.setattr(worker, "scan_source",
                        lambda bucket, key: worker.run_command([sys.executable, "-c", program, str(marker)]))
    worker.main()
    assert report(worker)["error"] == "SAST scan exceeded its time limit"
    pid = int(marker.read_text())
    # A dead process can remain a zombie until init reaps it; it must not be running.
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        if not state or state.startswith("Z"):
            break
        time.sleep(0.01)
    else:
        pytest.fail("scanner descendant survived the deadline")


def semgrep_result():
    return {"version": "1.183.0", "errors": [], "results": [
        {"check_id": "ush.fixture", "path": "app.py", "start": {"line": 4},
         "extra": {"message": "Unsafe SQL", "severity": "ERROR", "metadata": {"cwe": ["CWE-89"]},
                   "lines": "private-credential", "metavars": {"$QUERY": {"abstract_content": "private-credential"}}}},
    ]}


def source_tree(tmp_path, files: dict[str, str]) -> str:
    src = tmp_path / "src"
    for name, content in files.items():
        (src / name).parent.mkdir(parents=True, exist_ok=True)
        (src / name).write_text(content)
    return str(src)


APP = "import db\n\n\ndb.query('SELECT ' + private_credential)\n"


def test_semgrep_removes_source_text_and_metavariables_before_upload(worker, monkeypatch, tmp_path):
    monkeypatch.setattr(worker, "run_command", lambda *args, **kwargs: json.dumps(semgrep_result()))
    section = worker.run_semgrep(source_tree(tmp_path, {"app.py": APP}))
    assert "private-credential" not in json.dumps(section) and "private_credential" not in json.dumps(section)
    assert section["tool_version"] == "1.183.0"
    # Only a digest of the flagged code travels, so findings keep distinct identities without source text.
    snippet = parse_envelope({"reports": [section]})[0].snippet
    assert snippet is not None and snippet.startswith("sha256:")


def semgrep_rows(*lines: int) -> dict:
    return {"version": "1.183.0", "errors": [], "results": [
        {"check_id": "ush.fixture", "path": "app.py", "start": {"line": n}, "end": {"line": n},
         "extra": {"message": "Unsafe SQL", "severity": "ERROR", "metadata": {"cwe": ["CWE-89"]},
                   "lines": "requires login"}} for n in lines]}


def fingerprints(worker, monkeypatch, src: str, *lines: int) -> list[str]:
    monkeypatch.setattr(worker, "run_command", lambda *args, **kwargs: json.dumps(semgrep_rows(*lines)))
    return [fingerprint(f) for f in parse_envelope({"reports": [worker.run_semgrep(src)]})]


def test_two_different_findings_of_one_rule_in_one_file_stay_distinct(worker, monkeypatch, tmp_path):
    # Semgrep OSS reports every snippet as "requires login"; without our digest both collapse into one finding,
    # and a second injection next to a suppressed one would pass the PR gate.
    src = source_tree(tmp_path, {"app.py": "db.query('a' + x)\ndb.query('b' + y)\n"})
    first, second = fingerprints(worker, monkeypatch, src, 1, 2)
    assert first != second


def test_moving_flagged_code_keeps_its_fingerprint(worker, monkeypatch, tmp_path):
    before = fingerprints(worker, monkeypatch, source_tree(tmp_path / "a", {"app.py": "db.query('a' + x)\n"}), 1)
    after = fingerprints(worker, monkeypatch,
                         source_tree(tmp_path / "b", {"app.py": "\n\n# moved down\n  db.query('a'  +  x)\n"}), 4)
    assert before == after


def test_a_finding_outside_the_file_is_a_failure(worker, monkeypatch, tmp_path):
    with pytest.raises(ValueError):
        fingerprints(worker, monkeypatch, source_tree(tmp_path, {"app.py": "one line\n"}), 7)


@pytest.mark.parametrize("output", [{}, {"version": "fixture", "results": [], "errors": [{"type": "Timeout"}]},
                                    {"version": "fixture", "results": None}, {"results": []}])
def test_semgrep_incomplete_report_cannot_become_a_clean_scan(worker, monkeypatch, output):
    monkeypatch.setattr(worker, "run_command", lambda *args, **kwargs: json.dumps(output))
    with pytest.raises(ValueError):
        worker.run_semgrep("/unused")


@pytest.mark.parametrize("path", ["/etc/passwd", "../escape.py", "a/../../escape.py", "C:\\escape.py"])
def test_scanner_report_must_locate_findings_inside_source(worker, monkeypatch, path):
    output = semgrep_result()
    output["results"][0]["path"] = path
    monkeypatch.setattr(worker, "run_command", lambda *args, **kwargs: json.dumps(output))
    with pytest.raises(ValueError):
        worker.run_semgrep("/unused")


def test_gitleaks_removes_match_secret_and_other_unneeded_fields(worker, monkeypatch):
    output = [{"RuleID": "fixture", "Description": "Hardcoded credential", "File": "settings.py", "StartLine": 2,
               "Secret": "private-credential", "Match": "token=private-credential"}]
    Path(worker.SCRATCH, "gitleaks.json").write_text(json.dumps(output))
    monkeypatch.setattr(worker, "run_command", lambda *args, **kwargs: "8.30.1")
    section = worker.run_gitleaks("/unused")
    assert "private-credential" not in json.dumps(section)
    assert len(parse_envelope({"reports": [section]})) == 1


def test_gitleaks_missing_or_malformed_report_is_a_failure(worker, monkeypatch):
    monkeypatch.setattr(worker, "run_command", lambda *args, **kwargs: "8.30.1")
    with pytest.raises(FileNotFoundError):
        worker.run_gitleaks("/unused")
    Path(worker.SCRATCH, "gitleaks.json").write_text("null")
    with pytest.raises(ValueError):
        worker.run_gitleaks("/unused")


def test_tampered_gitleaks_release_is_refused_before_installation(monkeypatch):
    spec = importlib.util.spec_from_file_location("install_gitleaks", ROOT / "workers/sast/install_gitleaks.py")
    assert spec and spec.loader
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    monkeypatch.setattr(installer.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(installer.urllib.request, "urlopen", lambda *args, **kwargs: io.BytesIO(b"tampered"))
    with pytest.raises(ValueError, match="checksum"):
        installer.main()


def test_scan_deadline_cannot_be_mistaken_for_retryable_storage_io(worker, monkeypatch):
    monkeypatch.setenv("SCAN_TIMEOUT_SECONDS", "1")

    def io_retrying_download(bucket, key):
        try:
            time.sleep(20)
        except OSError:
            pytest.fail("the scan deadline was classified as retryable storage I/O")

    monkeypatch.setattr(worker, "scan_source", io_retrying_download)
    worker.main()
    assert report(worker)["error"] == "SAST scan exceeded its time limit"


def test_uploaded_ignore_contents_are_scanned_under_an_alias_and_restored_on_failure(worker):
    original = Path(worker.SCRATCH, ".gitleaksignore")
    original.write_text("settings.py:github-pat:1\n")
    with pytest.raises(RuntimeError):
        with worker.neutralize_uploaded_ignore(worker.SCRATCH) as aliases:
            assert not original.exists()
            assert len(aliases) == 1
            temporary = Path(worker.SCRATCH, next(iter(aliases)))
            assert temporary.read_text() == "settings.py:github-pat:1\n"
            assert aliases[temporary.name] == ".gitleaksignore"
            raise RuntimeError("scanner failure")
    assert original.read_text() == "settings.py:github-pat:1\n"
    assert not list(Path(worker.SCRATCH).glob("ush-policy-*.txt"))


def test_fatal_upload_failure_exits_nonzero_without_exposing_exception_text(worker, monkeypatch, caplog):
    def failed():
        raise RuntimeError("private-credential in a transport failure")

    monkeypatch.setattr(worker, "main", failed)
    assert worker.entrypoint() == 1
    assert JOB_ID in caplog.text
    assert "private-credential" not in caplog.text


def test_handled_scan_error_still_exits_zero_after_delivering_its_envelope(worker):
    # No source object: main emits a safe error envelope rather than crashing silently.
    assert worker.entrypoint() == 0
    assert "error" in report(worker)


def test_rule_messages_never_interpolate_matched_code():
    # Semgrep substitutes $VARS in messages with the matched code, which would carry source text into S3.
    messages = [line for line in (ROOT / "workers/sast/rules/semgrep.yml").read_text().splitlines()
                if line.strip().startswith("message:")]
    assert messages and not [m for m in messages if "$" in m]


def test_scanners_run_with_uploaded_suppressions_and_network_features_off(worker, monkeypatch, tmp_path):
    # The image tests prove these flags work but only run when built; this pins them in every CI run.
    commands = []

    def record(command, **kwargs):
        commands.append(command)
        if command[0] == "semgrep":
            return json.dumps({"version": "1.183.0", "errors": [], "results": []})
        if command[:2] == ["gitleaks", "dir"]:
            Path(command[command.index("--report-path") + 1]).write_text("[]")
        return "8.30.1"

    monkeypatch.setattr(worker, "run_command", record)
    src = source_tree(tmp_path, {"app.py": "x = 1\n"})
    worker.run_semgrep(src)
    worker.run_gitleaks(src)
    semgrep, gitleaks = commands[0], commands[1]
    for flag in ("--oss-only", "--metrics=off", "--disable-version-check", "--no-git-ignore",
                 "--x-ignore-semgrepignore-files", "--disable-nosem"):
        assert flag in semgrep
    assert semgrep[semgrep.index("--config") + 1] == "/rules/semgrep.yml"
    for flag in ("--ignore-gitleaks-allow", "--redact=100"):
        assert flag in gitleaks
    assert gitleaks[gitleaks.index("--config") + 1] == "/rules/gitleaks.toml"
