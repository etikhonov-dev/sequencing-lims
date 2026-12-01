import os
import time
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from celery.contrib.testing.worker import start_worker
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TransactionTestCase, override_settings

from config.celery import app
from tracking.models import Delivery
from .test_receiver import receiver_server


class CatalogWalkthrough(TransactionTestCase):
    def wait_for(self, dataset, state):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            dataset.refresh_from_db()
            if dataset.state == state:
                return
            time.sleep(0.05)
        self.fail(f"Expected {state}, observed {dataset.state}: {dataset.note}")

    def test_staff_release_ready_sibling_while_worker_recovers_missing_r2(self):
        requests = []

        def observe(receiver):
            def handle(environ, start_response):
                requests.append(environ["PATH_INFO"])
                return receiver(environ, start_response)
            return handle

        port = self.enterContext(receiver_server(observe))
        self.enterContext(override_settings(MANIFEST_BUCKET="walk-" + uuid4().hex,
                        MANIFEST_RETRY_DELAY=4, RECEIVER_URL=f"http://127.0.0.1:{port}/datasets"))
        self.enterContext(patch.dict(os.environ, DEMO_STAFF_PASSWORD="walkthrough-only"))
        call_command("seed_demo", stdout=StringIO())
        self.enterContext(start_worker(app, pool="solo", perform_ping_check=False))
        self.client.force_login(get_user_model().objects.get(username="operator"))
        ready, held = Delivery.objects.filter(run__legacy_id="R-020").order_by("sample__legacy_id")
        for dataset in (ready, held):
            self.client.post(f"/deliveries/{dataset.pk}/check/")
        self.wait_for(held, "retrying")
        self.wait_for(ready, "verified")
        self.assertEqual(held.attempts, 1)
        run_page = self.client.get("/runs/R-020/")
        for text in ("Ready for handoff", "Retry scheduled", held.r2_key):
            self.assertContains(run_page, text)

        self.client.post(f"/deliveries/{held.pk}/release/")
        self.assertEqual(requests, [])
        self.client.post(f"/deliveries/{ready.pk}/release/")
        ready.refresh_from_db()
        self.assertTrue(ready.receipt)
        self.assertEqual(requests, ["/datasets"])
        self.assertContains(self.client.get("/runs/R-020/"), ready.receipt)
        call_command("seed_demo", publish_late=True, stdout=StringIO())
        self.wait_for(held, "verified")
        self.assertEqual(held.attempts, 2)
        self.assertIsNone(held.delivered_at)
        self.assertFalse(held.receipt)
        self.assertEqual(requests, ["/datasets"])
