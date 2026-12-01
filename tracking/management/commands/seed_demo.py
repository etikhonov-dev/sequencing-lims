import gzip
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
        parser.add_argument("--publish-late", action="store_true", help="Publish the missing R2 object for S-0102.")

    def handle(self, *args, **options):
        password = os.environ.get("DEMO_STAFF_PASSWORD")
        if not password:
            raise CommandError("Set DEMO_STAFF_PASSWORD for the local demo account.")
        self.stdout.write(import_csv((settings.BASE_DIR / "examples/legacy.csv").read_bytes()))
        self.stdout.write(import_csv((settings.BASE_DIR / "examples/catalog.csv").read_bytes()))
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
        fixtures = [("R-020", "S-0101"), ("R-020", "S-0102"), ("R-021", "S-0101")]
        for run, sample in fixtures:
            delivery = Delivery.objects.select_related("run", "sample").get(
                run__legacy_id=run, sample__legacy_id=sample)
            files = [{"role": "R1", "key": delivery.r1_key}, {"role": "R2", "key": delivery.r2_key}]
            document = {"sample_id": sample, "run_id": run, "files": files}
            s3.put_object(Bucket=settings.MANIFEST_BUCKET, Key=delivery.manifest_key,
                          Body=json.dumps(document).encode(), ContentType="application/json")
            for ref in files:
                if sample == "S-0102" and ref["role"] == "R2" and not options["publish_late"]:
                    continue
                read = f"@synthetic-{sample}-{ref['role']}\nACGT\n+\nIIII\n".encode()
                s3.put_object(Bucket=settings.MANIFEST_BUCKET, Key=ref["key"], Body=gzip.compress(read, mtime=0))
            self.stdout.write(f"Published {delivery.manifest_key}")
