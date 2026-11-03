# Fake scanner for A4 and A7 (Rohit). Build from the repo root:
#   docker build -f workers/fake/Dockerfile --build-arg FAKE_MODE=report -t ush-fake .
# `scripts/push_images.sh fake` pushes it as ush/sast, so the SAST task definition runs it.
FROM python:3.12-slim
ARG FAKE_MODE=report
RUN pip install --no-cache-dir boto3==1.35.81
COPY core/ush_core /app/ush_core
COPY workers/fake/entrypoint.py /app/entrypoint.py
COPY tests/fixtures/semgrep.json /app/sample.json
RUN useradd --uid 10001 --no-create-home scanner
USER 10001
WORKDIR /app
ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 FAKE_MODE=${FAKE_MODE} FAKE_SAMPLE=/app/sample.json
ENTRYPOINT ["python", "/app/entrypoint.py"]
