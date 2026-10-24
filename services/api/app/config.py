"""All runtime settings come from environment variables (set by Terraform user data)."""

import os
from functools import lru_cache

import boto3


class Settings:
    region = os.environ.get("AWS_REGION", "us-east-1")
    bucket = os.environ.get("BUCKET", "")
    queue_url = os.environ.get("QUEUE_URL", "")
    jobs_table = os.environ.get("JOBS_TABLE", "ush_jobs")
    targets_table = os.environ.get("TARGETS_TABLE", "ush_targets")
    findings_table = os.environ.get("FINDINGS_TABLE", "ush_findings")
    webhook_secret_param = os.environ.get("WEBHOOK_SECRET_PARAM", "/ush/webhook_secret")
    github_token_param = os.environ.get("GITHUB_TOKEN_PARAM", "/ush/github_token")
    api_key_param = os.environ.get("API_KEY_PARAM", "")
    api_key = os.environ.get("API_KEY", "")  # local runs only; API_KEY_PARAM wins when set
    max_upload_bytes = int(os.environ.get("MAX_UPLOAD_BYTES", str(50 * 1024 * 1024)))
    link_ttl_seconds = 15 * 60
    allow_private_targets = os.environ.get("ALLOW_PRIVATE_TARGETS", "false").lower() == "true"


settings = Settings()


@lru_cache(maxsize=8)
def secret(name: str) -> str:
    """Read a SecureString from SSM Parameter Store once per process."""
    if not name:
        return ""
    ssm = boto3.client("ssm", region_name=settings.region)
    return ssm.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]
