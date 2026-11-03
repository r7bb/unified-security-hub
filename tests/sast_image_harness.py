"""Trusted container harness: run the real worker with a local zip and an in-memory S3 boundary."""

import errno
import importlib
import json
import os
import shutil
from pathlib import Path

from botocore.exceptions import ClientError


def main() -> None:
    assert os.getuid() == 10001
    try:
        Path("/app/write-test").write_text("forbidden")
    except OSError as exc:
        assert exc.errno in (errno.EROFS, errno.EACCES)
    else:
        raise AssertionError("root filesystem is writable")
    os.environ.update(AWS_DEFAULT_REGION="us-east-1", AWS_ACCESS_KEY_ID="testing", AWS_SECRET_ACCESS_KEY="testing",
                      AWS_EC2_METADATA_DISABLED="true", JOB_ID="3c2b1a0f-9e8d-4c7b-8a69-5f4e3d2c1b0a",
                      BUCKET="fixture", SOURCE_KEY="source.zip", REPORT_KEY="sast.raw.json")
    worker = importlib.import_module("entrypoint")
    reports: dict[str, bytes] = {}

    class Store:
        def download_file(self, bucket, key, filename, **kwargs):
            shutil.copyfile("/fixture/source.zip", filename)

        def put_object(self, **kwargs):
            assert kwargs["IfNoneMatch"] == "*" and kwargs["ServerSideEncryption"] == "AES256"
            if kwargs["Key"] in reports:
                raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
            reports[kwargs["Key"]] = kwargs["Body"]

    setattr(worker, "s3", Store())
    worker.main()
    assert not Path("/scratch/submitted-code-ran").exists(), "submitted source was executed"
    print(json.dumps(json.loads(reports["sast.raw.json"])))


if __name__ == "__main__":
    main()
