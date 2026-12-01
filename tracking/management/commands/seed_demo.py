import json
import os

from botocore.exceptions import ClientError
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from tracking.importer import import_csv
from tracking.models import Delivery
from tracking.storage import s3_client


class Command(BaseCommand):
    help = "Load the synthetic register and publish its example manifests to the demo bucket."

    def add_arguments(self, parser):
        parser.add_argument("--publish-late", action="store_true", help="Also publish the late S-0102 manifest.")

    def handle(self, *args, **options):
        password = os.environ.get("DEMO_STAFF_PASSWORD")
        if not password:
            raise CommandError("Set DEMO_STAFF_PASSWORD for the local demo account.")
        self.stdout.write(import_csv((settings.BASE_DIR / "examples/legacy.csv").read_bytes()))
        user, created = get_user_model().objects.get_or_create(username="operator", defaults={"is_staff": True})
        if created:
            user.set_password(password)
            user.save(update_fields=["password"])

        s3 = s3_client()
        try:
            s3.create_bucket(Bucket=settings.MANIFEST_BUCKET)
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "BucketAlreadyOwnedByYou":
                raise
        deliveries = Delivery.objects.select_related("sample", "run").filter(run__legacy_id="R-020")
        for delivery in deliveries:
            sample = delivery.sample.legacy_id
            if sample != "S-0101" and not (options["publish_late"] and sample == "S-0102"):
                continue
            document = {"sample_id": sample, "run_id": delivery.run.legacy_id, "files": [f"{sample}_reads.fastq.gz"]}
            s3.put_object(Bucket=settings.MANIFEST_BUCKET, Key=delivery.manifest_key,
                          Body=json.dumps(document).encode(), ContentType="application/json")
            self.stdout.write(f"Published {delivery.manifest_key}")
