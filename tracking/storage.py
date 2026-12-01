import json
from contextlib import closing

import boto3
from botocore.config import Config
from django.conf import settings


def s3_client():
    return boto3.client("s3", endpoint_url=settings.S3_ENDPOINT_URL, region_name="us-east-1",
                        config=Config(connect_timeout=3, read_timeout=5,
                                      retries={"total_max_attempts": 1}))


def validate_manifest(delivery):
    response = s3_client().get_object(Bucket=settings.MANIFEST_BUCKET, Key=delivery.manifest_key)
    with closing(response["Body"]) as body:
        if response["ContentLength"] > 65536:
            raise ValueError("Manifest exceeds 64 KiB.")
        manifest = json.loads(body.read())
    if not isinstance(manifest, dict) or (
        manifest.get("sample_id"), manifest.get("run_id")
    ) != (delivery.sample.legacy_id, delivery.run.legacy_id):
        raise ValueError("Manifest identifiers differ from the sample or run.")
    files = manifest.get("files")
    if not isinstance(files, list) or not files or not all(isinstance(f, str) and f.strip() for f in files):
        raise ValueError("Manifest requires a nonempty list of file names.")
