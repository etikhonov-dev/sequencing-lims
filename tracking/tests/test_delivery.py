import json
import time
from uuid import uuid4

from celery.contrib.testing.worker import start_worker
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase, override_settings

from config.celery import app
from tracking.models import Delivery, Run, Sample
from tracking.storage import s3_client


@override_settings(MANIFEST_RETRY_DELAY=2)
class DeliveryTests(TransactionTestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("operator", is_staff=True))
        sample = Sample.objects.create(legacy_id="S-TEST", registered_on="2026-10-01")
        run = Run.objects.create(legacy_id="R-TEST", completed_on="2026-10-02")
        self.delivery = Delivery.objects.create(sample=sample, run=run)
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
        self.s3.put_object(Bucket=self.bucket, Key=self.delivery.manifest_key,
                           Body=json.dumps({"sample_id": sample_id, "run_id": "R-TEST",
                                            "files": ["reads.fastq.gz"]}).encode())

    def test_worker_recovers_after_missing_s3_manifest(self):
        self.check()
        self.await_state("retrying")
        self.assertEqual(self.delivery.attempts, 1)
        self.assertIn("NoSuchKey", self.delivery.note)
        release = f"/deliveries/{self.delivery.pk}/release/"
        self.client.post(release)
        self.delivery.refresh_from_db()
        self.assertIsNone(self.delivery.delivered_at)
        self.put_manifest("S-TEST")
        self.await_state("verified")
        self.assertEqual(self.delivery.attempts, 2)
        self.assertIsNone(self.delivery.delivered_at)
        self.client.post(release)
        self.await_state("delivered")
        first = self.delivery.delivered_at
        self.client.post(release)
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.delivered_at, first)
        self.assertEqual(self.delivery.delivered_by.username, "operator")
        csv = b"sample_id,registered_on,run_id,completed_on\nS-TEST,2026-10-01,R-TEST,2026-10-02\n"
        self.client.post("/imports/", {"file": SimpleUploadedFile("legacy.csv", csv)})
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.state, "delivered")
        self.assertEqual(self.delivery.delivered_at, first)
        self.assertEqual(self.delivery.delivered_by.username, "operator")

    def test_wrong_sample_blocks_handoff(self):
        self.put_manifest("S-OTHER")
        self.check()
        self.await_state("blocked")
        self.assertEqual(self.delivery.attempts, 1)
        self.assertIsNone(self.delivery.verified_at)

    @override_settings(MANIFEST_RETRY_DELAY=0)
    def test_exhausted_retries_remain_blocked(self):
        self.check()
        self.await_state("blocked")
        self.assertEqual(self.delivery.attempts, 3)
        self.assertIsNone(self.delivery.verified_at)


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
