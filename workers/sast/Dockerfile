# B1. Build from the repository root; pin the base, scanners and AWS SDK.
FROM python:3.12-slim@sha256:b18b261e1b4974b4f321451ad5251ded85abb22c2b8b262da527dda1d031ab30 AS binary
COPY workers/sast/install_gitleaks.py /tmp/install_gitleaks.py
RUN python /tmp/install_gitleaks.py

FROM python:3.12-slim@sha256:b18b261e1b4974b4f321451ad5251ded85abb22c2b8b262da527dda1d031ab30
RUN pip install --no-cache-dir --disable-pip-version-check semgrep==1.183.0 boto3==1.35.81
COPY --from=binary /usr/local/bin/gitleaks /usr/local/bin/gitleaks
COPY core/ush_core /app/ush_core
COPY workers/sast/entrypoint.py /app/entrypoint.py
COPY workers/sast/rules /rules
RUN useradd --uid 10001 --no-create-home scanner && mkdir /scratch && chown 10001 /scratch
# Fargate mounts /scratch as root unless the image declares it a volume; this keeps it owned by the scanner.
VOLUME ["/scratch"]
ENV PYTHONPATH=/app HOME=/scratch TMPDIR=/scratch XDG_CACHE_HOME=/scratch/.cache \
    SEMGREP_SEND_METRICS=off SEMGREP_ENABLE_VERSION_CHECK=0 SEMGREP_SETTINGS_FILE=/scratch/semgrep-settings.yml \
    PYTHONDONTWRITEBYTECODE=1
USER 10001
WORKDIR /app
RUN semgrep scan --validate --config /rules/semgrep.yml --metrics=off --disable-version-check
ENTRYPOINT ["python", "/app/entrypoint.py"]
