import json
from contextlib import closing

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from django.conf import settings


def s3_client():
    return boto3.client("s3", endpoint_url=settings.S3_ENDPOINT_URL, region_name="us-east-1",
                        config=Config(connect_timeout=3, read_timeout=5,
                                      retries={"total_max_attempts": 1}))


class MissingRead(ValueError):
    """The registered object may still be arriving in the delivery bucket."""


def validate_manifest(delivery):
    if not delivery.application or delivery.read_layout != "paired-end":
        raise ValueError("Import the application and paired-end read layout before checking.")
    expected = {"R1": delivery.r1_key, "R2": delivery.r2_key}
    directory = delivery.manifest_key.rsplit("/", 1)[0] + "/"
    if (len(set(expected.values())) != 2 or
            any(not key.startswith(directory) or key == delivery.manifest_key for key in expected.values())):
        raise ValueError("Import two distinct read keys for this sample and run before checking.")

    client = s3_client()
    bucket = settings.MANIFEST_BUCKET
    response = client.get_object(Bucket=bucket, Key=delivery.manifest_key)
    with closing(response["Body"]) as body:
        if response["ContentLength"] > 65536:
            raise ValueError("Manifest exceeds 64 KiB.")
        manifest = json.loads(body.read())
    if not isinstance(manifest, dict) or (
        manifest.get("sample_id"), manifest.get("run_id")
    ) != (delivery.sample.legacy_id, delivery.run.legacy_id):
        raise ValueError("Manifest identifiers differ from the sample or run.")
    files = manifest.get("files")
    if not isinstance(files, list) or len(files) != 2:
        raise ValueError("Manifest must contain one R1 and one R2 entry.")
    for role, key in expected.items():
        if {"role": role, "key": key} not in files:
            raise ValueError(f"Manifest does not match registered {role}: {key}")
    for role, key in expected.items():
        try:
            client.head_object(Bucket=bucket, Key=key)
        except ClientError as exc:
            if exc.response["Error"]["Code"] in {"404", "NotFound", "NoSuchKey"}:
                raise MissingRead(f"Missing {role}: {key}") from exc
            raise
    return bucket
