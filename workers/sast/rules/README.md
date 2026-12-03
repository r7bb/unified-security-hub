# SAST rules

`semgrep.yml` is the project-owned pack of 16 rules for selected Python,
JavaScript/TypeScript and Java SQL injection, command injection, evaluation,
unsafe deserialization (YAML, pickle), TLS verification, weak hashes, path
traversal, SSRF, XSS and open-redirect patterns. Rules use static messages
and CWE metadata; source snippets and metavariables are removed before upload.

`gitleaks.toml` explicitly extends the default rules compiled into the pinned
Gitleaks binary. The trusted empty `.gitleaksignore` keeps uploaded ignore files
out of scanner configuration. Gitleaks allow-comments and Semgrep suppression
comments are disabled; suppression is a recorded API action.

Nothing is fetched at scan time. Any rule/version change must pass the opt-in
real-image tests documented in the worker README, including safe-code and
uploaded-suppression cases. These rules do not constitute exhaustive coverage.
