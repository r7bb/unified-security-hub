# OWNER: Allen (B1). Build from repo root: docker build -f workers/sast/Dockerfile -t ush-sast .
# TODO(Allen): pin semgrep and gitleaks versions, bake rule packs into /rules.
FROM python:3.12-slim
RUN pip install --no-cache-dir semgrep boto3
# TODO(Allen): install gitleaks binary (pinned release, checksum verified)
COPY core/ush_core /app/ush_core
COPY workers/sast/entrypoint.py /app/entrypoint.py
COPY workers/sast/rules /rules
RUN useradd --uid 10001 --no-create-home scanner && mkdir /scratch && chown 10001 /scratch
USER 10001
WORKDIR /app
ENV PYTHONPATH=/app HOME=/scratch
ENTRYPOINT ["python", "/app/entrypoint.py"]
