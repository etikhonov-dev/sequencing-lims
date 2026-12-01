import io
import json

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.conf import settings
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from tracking.handoff import catalog_payload
from tracking.importer import import_csv
from tracking.models import Delivery
from .test_receiver import receiver_server, submit


class HandoffTests(TransactionTestCase):
    def setUp(self):
        self.catalog = (settings.BASE_DIR / "examples/catalog.csv").read_bytes()
        import_csv(self.catalog)
        self.ready = Delivery.objects.select_related("sample", "run").get(
            sample__legacy_id="S-0101", run__legacy_id="R-020")
        self.held = Delivery.objects.get(sample__legacy_id="S-0102", run=self.ready.run)
        self.ready.verified_bucket = settings.MANIFEST_BUCKET
        self.ready.state = "verified"
        self.ready.pair_verified_at = timezone.now()
        self.ready.save()
        self.alice = get_user_model().objects.create_user("alice", is_staff=True)
        self.bob = get_user_model().objects.create_user("bob", is_staff=True)
        self.client.force_login(self.alice)
        self.calls = []
        self.lose_response = False

        def observe(app):
            def middleware(environ, start_response):
                body = environ["wsgi.input"].read(int(environ["CONTENT_LENGTH"]))
                self.calls.append(json.loads(body))
                environ["wsgi.input"] = io.BytesIO(body)
                if self.lose_response:
                    self.lose_response = False
                    app(environ, lambda *_: None)  # Receiver committed before the connection broke.
                    start_response("201 Created", [("Content-Length", "1000")])
                    return [b"{"]
                return app(environ, start_response)
            return middleware

        port = self.enterContext(receiver_server(observe))
        self.port = port
        self.enterContext(override_settings(RECEIVER_URL=f"http://127.0.0.1:{port}/datasets"))

    def release(self, delivery):
        return self.client.post(f"/deliveries/{delivery.pk}/release/", follow=True)

    def test_incomplete_or_unprivileged_handoff_sends_nothing(self):
        self.held.state = "retrying"
        self.held.note = "Missing R2: " + self.held.r2_key
        self.held.save()
        self.assertContains(self.release(self.held), self.held.r2_key)
        self.client.logout()
        url = f"/deliveries/{self.ready.pk}/release/"
        self.assertEqual(self.client.post(url).status_code, 302)
        self.client.force_login(get_user_model().objects.create_user("visitor"))
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertEqual(self.calls, [])

    def test_lost_response_can_be_recovered_by_another_operator(self):
        self.lose_response = True
        first = self.release(self.ready)
        self.ready.refresh_from_db()
        self.assertEqual(self.ready.initiated_by, self.alice)
        initiated_at = self.ready.initiated_at
        self.assertIsNotNone(initiated_at)
        self.assertFalse(self.ready.receipt)
        self.assertContains(first, "confirm", status_code=200)
        self.assertIsNone(self.ready.delivered_at)
        # Simulate an administrative correction between requests, outside the immutable importer.
        sample = self.ready.sample
        sample.preservation = "FF"
        sample.save(update_fields=["preservation"])
        self.client.force_login(self.bob)
        self.release(self.ready)
        self.ready.refresh_from_db()
        expected = {"dataset_id": self.ready.dataset_id, "sample_id": "S-0101", "run_id": "R-020",
                    "sample_type": self.ready.sample.sample_type, "preservation": None,
                    "application": "bulk RNA-seq", "library_prep": self.ready.library_prep or None,
                    "read_layout": "paired-end", "files": [
                        {"role": role, "bucket": settings.MANIFEST_BUCKET,
                         "key": f"runs/R-020/S-0101/{role}.fastq.gz"} for role in ("R1", "R2")]}
        self.assertEqual(self.calls, [expected, expected])
        self.assertEqual(self.ready.delivered_by, self.alice)
        self.assertEqual(self.ready.initiated_at, initiated_at)
        self.assertEqual(self.ready.state, "delivered")
        receipt, delivered_at = self.ready.receipt, self.ready.delivered_at
        self.assertTrue(receipt)
        self.assertGreaterEqual(delivered_at, initiated_at)
        self.assertEqual(submit(self.port, expected), (200, {"dataset_id": self.ready.dataset_id,
                                                              "receipt": receipt}))
        sample.preservation = ""
        sample.save(update_fields=["preservation"])
        replay = self.client.post("/imports/", {"file": SimpleUploadedFile("catalog.csv", self.catalog)}, follow=True)
        self.assertContains(replay, "Added 0 samples, 0 runs and 0 delivery records.")
        self.release(self.ready)
        self.ready.refresh_from_db()
        self.assertEqual((self.ready.receipt, self.ready.delivered_at), (receipt, delivered_at))
        self.held.refresh_from_db()
        self.assertFalse(self.held.receipt)
        self.assertEqual(len(self.calls), 3)

    def test_conflict_requires_reconciliation(self):
        original = {**catalog_payload(self.ready), "application": "different assay"}
        self.assertEqual(submit(self.port, original)[0], 201)
        response = self.release(self.ready)
        self.ready.refresh_from_db()
        self.assertFalse(self.ready.receipt)
        self.assertIsNone(self.ready.delivered_at)
        self.assertContains(response, "conflict")
