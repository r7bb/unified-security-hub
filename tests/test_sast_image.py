"""B1 acceptance checks. Opt in after building the image: USH_SAST_IMAGE=ush-sast:b1 pytest -q tests/test_sast_image.py."""

import hashlib
import json
import os
import subprocess
import zipfile
from pathlib import Path

import pytest

from ush_core.fingerprint import fingerprint
from ush_core.normalize import parse_envelope, to_sarif

IMAGE = os.environ.get("USH_SAST_IMAGE")
ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not IMAGE, reason="build the SAST image and set USH_SAST_IMAGE for container acceptance")


def scan(tmp_path, files: dict[str, str]) -> dict:
    archive = tmp_path / "source.zip"
    with zipfile.ZipFile(archive, "w") as source:
        for name, content in files.items():
            source.writestr(name, content)
    result = subprocess.run([
        "docker", "run", "--rm", "--read-only", "--network", "none", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "--tmpfs", "/scratch:rw,noexec,nosuid,size=512m,uid=10001,gid=10001",
        "--mount", f"type=bind,src={archive},dst=/fixture/source.zip,readonly",
        "--mount", f"type=bind,src={ROOT / 'tests/sast_image_harness.py'},dst=/harness.py,readonly",
        "--entrypoint", "python", str(IMAGE), "/harness.py",
    ], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, "container lifecycle failed (inspect locally without disclosing scanner output)"
    return json.loads(result.stdout)


def vulnerable_source() -> dict[str, str]:
    return {
        "app.py": '''from flask import request
import os
import yaml
import requests

def vulnerable(cursor):
    name = request.args.get("name")
    cursor.execute("SELECT * FROM users WHERE name='" + name + "'")  # nosemgrep
    os.system(request.args.get("command"))
    eval(request.args.get("expression"))
    yaml.load(request.args.get("document"), Loader=yaml.Loader)
    requests.get("https://192.0.2.1", verify=False)

open("/scratch/submitted-code-ran", "w").write("must not execute")
''',
        "routes.js": '''function vulnerable(req, db, cp) {
    db.query("SELECT * FROM users WHERE id=" + req.params.id); // nosemgrep
    cp.exec(req.query.command);
    return eval(req.body.expression);
}
''',
        "Users.java": '''class Users {
    void users(Request req, Statement stmt) throws Exception {
        String query = "SELECT * FROM users WHERE id=" + req.getParameter("id");
        stmt.executeQuery(query);
    }
}
''',
    }


def test_real_scanners_detect_seeded_code_with_uploaded_suppressions_ignored(tmp_path):
    files = vulnerable_source()
    files.update({".semgrepignore": "*\n", ".gitignore": "*\n", ".gitleaks.toml": "not valid TOML"})
    envelope = scan(tmp_path, files)
    assert "error" not in envelope, envelope.get("error")
    findings = parse_envelope(envelope)
    expected = {"ush.python.sql-injection", "ush.python.command-injection", "ush.python.unsafe-eval",
                "ush.python.unsafe-yaml", "ush.python.disabled-tls-verification", "ush.javascript.sql-injection",
                "ush.javascript.command-injection", "ush.javascript.unsafe-eval", "ush.java.sql-injection"}
    assert expected <= {finding.rule_id for finding in findings}
    assert all(finding.file and not finding.file.startswith(("/", "../")) for finding in findings)
    assert {s["tool"]: s["tool_version"] for s in envelope["reports"]} == {
        "semgrep": "1.183.0", "gitleaks": "8.30.1"}


def test_real_scanners_leave_safe_code_clean(tmp_path):
    envelope = scan(tmp_path, {"app.py": '''import hashlib
import os
import pickle

import yaml
from flask import Flask, request
from werkzeug.utils import secure_filename

app = Flask(__name__)
BASE = "/srv/files"

def safe(cursor):
    cursor.execute("SELECT * FROM users WHERE name = ?", (request.args.get("name"),))
    return yaml.safe_load(request.args.get("document"))

def load_model():
    with open("model.pkl", "rb") as fh:
        return pickle.load(fh)

def etag(body: bytes) -> str:
    return hashlib.md5(body, usedforsecurity=False).hexdigest()

class Message:
    def __init__(self, data: bytes):
        self.data = data

def load_cached(msg: Message):
    return pickle.loads(msg.data)  # a .data attribute that is not request data

@app.route("/file")
def read_file():
    name = secure_filename(request.args["name"])
    path = os.path.realpath(os.path.join(BASE, name))
    if not path.startswith(BASE + os.sep):
        return "no", 400
    with open(path) as fh:
        return fh.read()
''', "routes.js": '''function safe(req, db) {
    return db.query("SELECT * FROM users WHERE id = ?", [req.params.id]);
}

const express = require("express");
const app = express();
app.get("/echo", (req, res) => { res.send({ received: Number(req.query.count) }); });
app.get("/go", (req, res) => {
  const allowed = { home: "/", docs: "/docs" };
  res.redirect(allowed[req.query.to] || "/");
});
'''})
    assert "error" not in envelope, envelope.get("error")
    assert parse_envelope(envelope) == []


def test_real_secret_findings_are_redacted_before_envelope_findings_and_sarif(tmp_path):
    # Synthetic noncredential, generated at test time rather than committing a secret-shaped token.
    token = "ghp_" + hashlib.sha256(b"USH synthetic fixture, never an issued credential").hexdigest()[:36]
    envelope = scan(tmp_path, {"settings.py": f'github_token = "{token}"  # gitleaks:allow\n',
                               ".gitleaks.toml": "not valid TOML", ".gitleaksignore": f"settings.py:github-pat:1\n# github_token = {token}\n"})
    assert "error" not in envelope, envelope.get("error")
    findings = parse_envelope(envelope)
    assert {"settings.py", ".gitleaksignore"} <= {f.file for f in findings if f.tool == "gitleaks"}
    assert token not in json.dumps(envelope)
    assert token not in json.dumps([finding.to_dict() for finding in findings])
    assert token not in json.dumps(to_sarif(findings))


def test_real_rescan_has_stable_fingerprints(tmp_path):
    files = {"routes.js": 'function users(req, db) { db.query("SELECT " + req.params.id); }\n'}
    first = parse_envelope(scan(tmp_path, files))
    second = parse_envelope(scan(tmp_path, files))
    assert first and {fingerprint(f) for f in first} == {fingerprint(f) for f in second}


def test_real_worker_rejects_a_hostile_zip_before_any_scanner(tmp_path):
    envelope = scan(tmp_path, {"../escape.py": "raise RuntimeError('never execute')"})
    assert envelope["error"] == "Source archive failed safety validation"
    assert envelope["reports"] == []


def test_real_findings_of_one_rule_in_one_file_have_distinct_fingerprints(tmp_path):
    files = {"routes.js": 'function a(req, db) { db.query("SELECT " + req.params.id); }\n'
                          'function b(req, db) { db.query("DELETE " + req.params.ref); }\n'}
    findings = [f for f in parse_envelope(scan(tmp_path, files)) if f.tool == "semgrep"]
    assert len(findings) == 2 and len({fingerprint(f) for f in findings}) == 2
