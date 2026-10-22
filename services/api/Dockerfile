# Build from the repo root:  docker build -f services/api/Dockerfile -t ush-api .
FROM python:3.12-slim
WORKDIR /srv
COPY services/api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY core/ush_core ./ush_core
COPY services/api/app ./app
RUN useradd --uid 10001 --no-create-home appuser
USER 10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
