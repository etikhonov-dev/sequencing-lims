from uuid import uuid4

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone

from tracking.models import Delivery


class CatalogMigrationTests(TransactionTestCase):
    def test_upgrade_preserves_history_without_inventing_pair_or_receipt(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        baseline = [("tracking", "0001_initial")]
        executor.migrate(baseline)
        old = executor.loader.project_state(baseline).apps
        sample = old.get_model("tracking", "Sample").objects.create(
            legacy_id="S-OLD", registered_on="2026-10-01")
        operator = old.get_model("auth", "User").objects.create(username="original-operator")
        when = timezone.now()
        previous = {}
        for state in ("pending", "queued", "retrying", "verified", "delivered"):
            run = old.get_model("tracking", "Run").objects.create(
                legacy_id=state, completed_on="2026-10-02")
            row = old.get_model("tracking", "Delivery").objects.create(
                sample=sample, run=run, state=state, check_id=uuid4(),
                verified_at=when if state in ("verified", "delivered") else None,
                delivered_by=operator if state == "delivered" else None,
                delivered_at=when if state == "delivered" else None)
            previous[state] = row.pk, run.pk

        MigrationExecutor(connection).migrate(latest)
        for state, (pk, run_pk) in previous.items():
            row = Delivery.objects.get(pk=pk)
            self.assertEqual((row.sample_id, row.run_id), (sample.pk, run_pk))
            self.assertIsNone(row.pair_verified_at)
            self.assertEqual(row.receipt, "")
            if state == "delivered":
                self.assertEqual((row.state, row.delivered_at, row.delivered_by_id),
                                 ("delivered", when, operator.pk))
            else:
                self.assertEqual(row.state, "pending")
            if state in ("queued", "retrying", "verified"):
                self.assertIsNone(row.check_id)
            if state in ("verified", "delivered"):
                self.assertEqual(row.verified_at, when)
