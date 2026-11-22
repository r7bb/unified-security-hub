FROM python:3.12-slim-bookworm@sha256:e697c81897302a4c4333bade000d98038fbb21eb064f8ee1fd42d02ebcd9d337
RUN pip install --no-cache-dir --disable-pip-version-check boto3==1.35.81
COPY workers/juice_shop/proxy.py /app/proxy.py
RUN useradd --uid 10001 --no-create-home target
USER 10001
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
ENTRYPOINT ["python", "/app/proxy.py"]
