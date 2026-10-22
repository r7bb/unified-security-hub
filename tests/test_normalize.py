from ush_core.models import ScanType
from ush_core.normalize import parse_envelope, to_sarif
from ush_core.severity import Severity

SEMGREP = {"results": [{
    "check_id": "javascript.express.sqli",
    "path": "routes/users.js",
    "start": {"line": 42},
    "extra": {"message": "Possible SQL injection", "severity": "ERROR",
              "lines": "db.query('SELECT * FROM users WHERE id=' + req.params.id)",
              "metadata": {"cwe": ["CWE-89: SQL Injection"]}},
}]}

ZAP = {"site": [{"alerts": [{
    "pluginid": "40018", "alert": "SQL Injection", "riskcode": "3", "cweid": "89",
    "instances": [{"uri": "http://demo.example.com/users/5?x=1", "method": "GET", "param": "id"}],
}]}]}


def test_parse_semgrep_and_zap():
    sast = parse_envelope({"reports": [{"tool": "semgrep", "output": SEMGREP}]})
    pen = parse_envelope({"reports": [{"tool": "zap", "output": ZAP}]})
    assert sast[0].severity == Severity.HIGH and sast[0].cwe == ["CWE-89"]
    assert pen[0].scan_type == ScanType.PENTEST and pen[0].endpoint == "/users/5"
    assert pen[0].cwe == ["CWE-89"]


def test_gitleaks_never_keeps_secret():
    rows = [{"RuleID": "aws-access-key", "File": "config.js", "StartLine": 3,
             "Secret": "AKIAEXAMPLE", "Match": "key=AKIAEXAMPLE"}]
    out = parse_envelope({"reports": [{"tool": "gitleaks", "output": rows}]})
    assert "AKIAEXAMPLE" not in str(out[0].to_dict())


def test_sarif_shape():
    findings = parse_envelope({"reports": [{"tool": "semgrep", "output": SEMGREP},
                                           {"tool": "zap", "output": ZAP}]})
    log = to_sarif(findings)
    assert log["version"] == "2.1.0"
    assert len(log["runs"]) == 2
    result = log["runs"][0]["results"][0]
    assert result["level"] == "error"
    assert "ushFingerprint/v1" in result["partialFingerprints"]
