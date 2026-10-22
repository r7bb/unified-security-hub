"""Turn raw scanner output into Findings and SARIF 2.1.0.

Workers write a raw envelope (docs/CONTRACTS.md). This module reads it.
To support a new tool, add one parser function and register it in PARSERS.
"""

from urllib.parse import urlparse

from .fingerprint import fingerprint
from .models import Finding, ScanType
from .severity import SARIF_LEVEL, SEMGREP, ZAP_RISKCODE, Severity


def parse_semgrep(output: dict) -> list[Finding]:
    findings = []
    for r in output.get("results", []):
        extra = r.get("extra", {})
        cwe = extra.get("metadata", {}).get("cwe", [])
        cwe = [cwe] if isinstance(cwe, str) else list(cwe)
        findings.append(Finding(
            scan_type=ScanType.SAST,
            tool="semgrep",
            rule_id=r.get("check_id", "unknown"),
            severity=SEMGREP.get(str(extra.get("severity", "")).upper(), Severity.MEDIUM),
            message=extra.get("message", ""),
            cwe=[c.split(":", 1)[0].strip() for c in cwe],
            file=r.get("path"),
            line=r.get("start", {}).get("line"),
            snippet=extra.get("lines"),
        ))
    return findings


def parse_gitleaks(output: list | dict) -> list[Finding]:
    rows = output if isinstance(output, list) else output.get("findings", [])
    return [Finding(
        scan_type=ScanType.SAST,
        tool="gitleaks",
        rule_id=f"secret.{row.get('RuleID', 'unknown')}",
        severity=Severity.HIGH,
        message=row.get("Description", "Hardcoded secret"),
        cwe=["CWE-798"],
        file=row.get("File"),
        line=row.get("StartLine"),
        # Never keep the secret itself. Hash identity uses the match shape only.
        snippet=f"{row.get('RuleID')}@{row.get('File')}:{row.get('StartLine')}",
    ) for row in rows]


def parse_zap(output: dict) -> list[Finding]:
    findings = []
    for site in output.get("site", []):
        for alert in site.get("alerts", []):
            cwe = str(alert.get("cweid", "")).strip()
            for inst in alert.get("instances", []) or [{}]:
                findings.append(Finding(
                    scan_type=ScanType.PENTEST,
                    tool="zap",
                    rule_id=f"zap.{alert.get('pluginid', 'unknown')}",
                    severity=ZAP_RISKCODE.get(str(alert.get("riskcode", "")), Severity.INFO),
                    message=alert.get("alert") or alert.get("name", ""),
                    cwe=[f"CWE-{cwe}"] if cwe and cwe not in ("0", "-1") else [],
                    method=(inst.get("method") or "GET").upper(),
                    endpoint=urlparse(inst.get("uri", "")).path or "/",
                    parameter=inst.get("param") or None,
                ))
    return findings


PARSERS = {"semgrep": parse_semgrep, "gitleaks": parse_gitleaks, "zap": parse_zap}


def parse_envelope(envelope: dict) -> list[Finding]:
    """Parse every tool section in a raw worker envelope."""
    findings: list[Finding] = []
    for section in envelope.get("reports", []):
        parser = PARSERS.get(section.get("tool"))
        if parser is None:
            raise ValueError(f"no parser registered for tool {section.get('tool')!r}")
        findings.extend(parser(section.get("output") or {}))
    return findings


def to_sarif(findings: list[Finding], statuses: dict[str, str] | None = None) -> dict:
    """Build one SARIF 2.1.0 log with a run per tool. Fingerprints go in partialFingerprints."""
    statuses = statuses or {}
    runs: dict[str, dict] = {}
    for f in findings:
        run = runs.setdefault(f.tool, {"tool": {"driver": {"name": f.tool, "rules": []}}, "results": []})
        fp = fingerprint(f)
        if f.scan_type == ScanType.SAST:
            location = {"physicalLocation": {
                "artifactLocation": {"uri": f.file or ""},
                "region": {"startLine": f.line or 1},
            }}
        else:
            location = {"logicalLocations": [{"fullyQualifiedName": f"{f.method} {f.endpoint}",
                                              "kind": "endpoint"}]}
        run["results"].append({
            "ruleId": f.rule_id,
            "level": SARIF_LEVEL[f.severity],
            "message": {"text": f.message},
            "locations": [location],
            "partialFingerprints": {"ushFingerprint/v1": fp},
            "properties": {"severity": f.severity.name, "cwe": f.cwe,
                           "parameter": f.parameter, "status": statuses.get(fp)},
        })
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": list(runs.values()),
    }
