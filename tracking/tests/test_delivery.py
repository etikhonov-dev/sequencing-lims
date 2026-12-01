import json
import time
from types import SimpleNamespace
from uuid import uuid4

from celery.contrib.testing.worker import start_worker
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TransactionTestCase, override_settings

from config.celery import app
from tracking.models import Delivery, Run, Sample
from tracking.storage import s3_client, validate_manifest


class ManifestTests(SimpleTestCase):
    def setUp(self):
        self.bucket = "test-" + uuid4().hex
        self.enterContext(override_settings(MANIFEST_BUCKET=self.bucket))
        self.s3 = s3_client()
        self.s3.create_bucket(Bucket=self.bucket)
        prefix = "runs/R-TEST/S-TEST/"
        self.delivery = SimpleNamespace(
            sample=SimpleNamespace(legacy_id="S-TEST"), run=SimpleNamespace(legacy_id="R-TEST"),
            application="bulk RNA-seq", read_layout="paired-end", r1_key=prefix + "R1.fastq.gz",
            r2_key=prefix + "R2.fastq.gz", manifest_key=prefix + "manifest.json",
        )
        self.files = [{"role": "R1", "key": self.delivery.r1_key}, {"role": "R2", "key": self.delivery.r2_key}]
        for ref in self.files:
            self.s3.put_object(Bucket=self.bucket, Key=ref["key"], Body=b"fixture")

    def publish(self, files, sample="S-TEST", run="R-TEST"):
        doc = {"sample_id": sample, "run_id": run, "files": files}
        self.s3.put_object(Bucket=self.bucket, Key=self.delivery.manifest_key, Body=json.dumps(doc).encode())

    def test_accepts_distinct_role_labelled_objects_in_either_order(self):
        self.publish(list(reversed(self.files)))
        validate_manifest(self.delivery)

    def test_rejects_wrong_role_reference_or_identity(self):
        for files, sample, run in [
            ([self.files[0], self.files[0]], "S-TEST", "R-TEST"),
            ([self.files[0], {"role": "R2", "key": self.delivery.r1_key}], "S-TEST", "R-TEST"),
            ([{"role": "R1", "key": self.delivery.r2_key}, {"role": "R2", "key": self.delivery.r1_key}],
             "S-TEST", "R-TEST"),
            ([self.files[0], {"role": "R2", "key": "runs/R-TEST/S-OTHER/R2.fastq.gz"}], "S-TEST", "R-TEST"),
            ([self.files[0], {"role": "R2", "key": "runs/R-OTHER/S-TEST/R2.fastq.gz"}], "S-TEST", "R-TEST"),
            (self.files, "S-OTHER", "R-TEST"), (self.files, "S-TEST", "R-OTHER"),
            (["old.fastq.gz"], "S-TEST", "R-TEST"),
        ]:
            with self.subTest(files=files, sample=sample, run=run):
                self.publish(files, sample, run)
                with self.assertRaisesRegex(ValueError, "Manifest"):
                    validate_manifest(self.delivery)

    def test_requires_assay_layout_and_both_expected_references(self):
        self.publish(self.files)
        for field in ("application", "read_layout", "r1_key", "r2_key"):
            with self.subTest(field=field):
                values = vars(self.delivery) | {field: ""}
                with self.assertRaises(ValueError):
                    validate_manifest(SimpleNamespace(**values))


@override_settings(MANIFEST_RETRY_DELAY=2)
class DeliveryTests(TransactionTestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("operator", is_staff=True))
        sample = Sample.objects.create(legacy_id="S-TEST", registered_on="2026-10-01")
        run = Run.objects.create(legacy_id="R-TEST", completed_on="2026-10-02")
        prefix = "runs/R-TEST/S-TEST/"
        self.delivery = Delivery.objects.create(sample=sample, run=run, application="bulk RNA-seq",
                                                read_layout="paired-end", r1_key=prefix + "R1.fastq.gz",
                                                r2_key=prefix + "R2.fastq.gz")
        self.bucket = "test-" + uuid4().hex
        self.enterContext(override_settings(MANIFEST_BUCKET=self.bucket))
        self.s3 = s3_client()
        self.s3.create_bucket(Bucket=self.bucket)
        self.enterContext(start_worker(app, pool="solo", perform_ping_check=False))

    def await_state(self, state):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            self.delivery.refresh_from_db()
            if self.delivery.state == state:
                return
            time.sleep(0.05)
        self.fail(f"Expected {state}, observed {self.delivery.state}: {self.delivery.note}")

    def check(self):
        response = self.client.post(f"/deliveries/{self.delivery.pk}/check/")
        self.assertEqual(response.status_code, 302)

    def put_manifest(self, sample_id):
        files = [{"role": "R1", "key": self.delivery.r1_key}, {"role": "R2", "key": self.delivery.r2_key}]
        doc = {"sample_id": sample_id, "run_id": "R-TEST", "files": files}
        self.s3.put_object(Bucket=self.bucket, Key=self.delivery.manifest_key, Body=json.dumps(doc).encode())
        self.s3.put_object(Bucket=self.bucket, Key=self.delivery.r1_key, Body=b"fixture")

    def test_worker_recovers_after_missing_r2(self):
        self.put_manifest("S-TEST")
        self.check()
        self.await_state("retrying")
        self.assertEqual(self.delivery.attempts, 1)
        self.assertIn("R2", self.delivery.note)
        self.assertIn(self.delivery.r2_key, self.delivery.note)
        self.assertIsNone(self.delivery.pair_verified_at)
        self.client.post(f"/deliveries/{self.delivery.pk}/release/")
        self.s3.put_object(Bucket=self.bucket, Key=self.delivery.r2_key, Body=b"fixture")
        self.await_state("verified")
        self.assertEqual(self.delivery.attempts, 2)
        self.assertEqual(self.delivery.verified_bucket, self.bucket)
        self.assertIsNotNone(self.delivery.pair_verified_at)
        self.assertEqual(self.delivery.sample.preservation, "")
        self.assertIsNone(self.delivery.delivered_at)
        self.assertFalse(self.delivery.receipt)

    def test_wrong_sample_blocks_handoff(self):
        self.put_manifest("S-OTHER")
        self.check()
        self.await_state("blocked")
        self.assertEqual(self.delivery.attempts, 1)
        self.assertIsNone(self.delivery.verified_at)

    @override_settings(MANIFEST_RETRY_DELAY=0)
    def test_exhausted_retries_remain_blocked(self):
        self.put_manifest("S-TEST")
        self.check()
        self.await_state("blocked")
        self.assertEqual(self.delivery.attempts, 3)
        self.assertIn(self.delivery.r2_key, self.delivery.note)
        self.assertContains(self.client.get("/samples/S-TEST/"), "Restart check")
        self.assertIsNone(self.delivery.verified_at)
        self.s3.put_object(Bucket=self.bucket, Key=self.delivery.r2_key, Body=b"fixture")
        self.check()
        self.await_state("verified")
        self.assertEqual(self.delivery.attempts, 1)
        self.assertIsNotNone(self.delivery.pair_verified_at)
        self.assertFalse(self.delivery.receipt)


class RetryPublicationTests(TransactionTestCase):
    def test_broker_rejecting_retry_marks_check_blocked(self):
        from unittest.mock import patch

        from botocore.exceptions import EndpointConnectionError
        from celery.exceptions import Reject
        from tracking.tasks import check_manifest

        sample = Sample.objects.create(legacy_id="S-1", registered_on="2026-10-01")
        run = Run.objects.create(legacy_id="R-1", completed_on="2026-10-02")
        ticket = uuid4()
        delivery = Delivery.objects.create(sample=sample, run=run, check_id=ticket, state="queued")
        with patch("tracking.tasks.validate_manifest", side_effect=EndpointConnectionError(endpoint_url="demo")), \
             patch.object(check_manifest, "retry", side_effect=Reject("broker unavailable", requeue=False)):
            check_manifest.apply(args=[delivery.pk], task_id=str(ticket))
        delivery.refresh_from_db()
        self.assertEqual(delivery.state, "blocked")
        self.assertIn("queue", delivery.note.lower())
        self.assertEqual(delivery.attempts, 1)
