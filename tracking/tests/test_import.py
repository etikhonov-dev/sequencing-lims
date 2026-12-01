from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from tracking.models import Delivery, Run, Sample

FIXTURE = Path(__file__).resolve().parents[2] / "examples/legacy.csv"


class ImportTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("operator", is_staff=True))

    def upload(self, data):
        upload = SimpleUploadedFile("legacy.csv", data, content_type="text/csv")
        return self.client.post("/imports/", {"file": upload}, follow=True)

    def test_replay_preserves_ids_and_row_counts(self):
        data = FIXTURE.read_bytes()
        self.assertContains(self.upload(data), "3 samples")
        models = (Sample, Run, Delivery)

        def identities():
            return [list(model.objects.order_by("pk").values()) for model in models]

        before = identities()
        self.assertEqual(list(map(len, before)), [3, 2, 3])
        self.assertContains(self.upload(data), "0 samples")
        self.assertEqual(identities(), before)
        trace = self.client.get("/samples/S-0101/")
        for run in ("R-020", "R-021"):
            self.assertContains(trace, run)

    def test_conflicting_record_rolls_back_whole_file(self):
        self.upload(FIXTURE.read_bytes())
        response = self.upload(b"sample_id,registered_on,run_id,completed_on\n"
                               b"S-NEW,2026-10-10,,\nS-0101,2026-10-11,,\n")
        self.assertContains(response, "Row 3")
        self.assertFalse(Sample.objects.filter(legacy_id="S-NEW").exists())

    def test_run_search_shows_only_matching_links(self):
        self.upload(FIXTURE.read_bytes())
        response = self.client.get("/", {"q": "R-021"})
        self.assertContains(response, "S-0101")
        self.assertNotContains(response, "R-020")

    def test_staff_access_required(self):
        self.client.logout()
        self.assertEqual(self.client.get("/").status_code, 302)
        self.client.force_login(get_user_model().objects.create_user("visitor"))
        self.assertEqual(self.client.get("/").status_code, 403)
        self.assertEqual(self.client.post("/imports/").status_code, 403)

    def test_enrichment_preserves_legacy_links_and_receipt_on_both_replays(self):
        legacy = FIXTURE.read_bytes()
        catalog = FIXTURE.with_name("catalog.csv").read_bytes()
        self.upload(legacy)
        before_links = list(Delivery.objects.order_by("pk").values_list("pk", "sample_id", "run_id"))
        self.assertContains(self.upload(catalog), "Added 0 samples, 0 runs and 0 delivery records.")
        self.assertEqual(list(Delivery.objects.order_by("pk").values_list("pk", "sample_id", "run_id")),
                         before_links)
        first = Delivery.objects.get(run__legacy_id="R-020", sample__legacy_id="S-0101")
        self.assertEqual(first.dataset_id, "DS:R-020:S-0101")
        self.assertEqual(first.read_layout, "paired-end")
        self.assertEqual(first.application, "bulk RNA-seq")
        self.assertEqual(first.sample.preservation, "")
        self.assertNotEqual(first.r1_key, first.r2_key)
        self.assertEqual(len({d.dataset_id for d in Delivery.objects.all()}), 3)
        operator = get_user_model().objects.get(username="operator")
        Delivery.objects.filter(pk=first.pk).update(state="delivered", receipt="demo-receipt",
                                                    delivered_at="2026-10-18T12:00:00Z", delivered_by=operator)
        def snapshot():
            return [list(model.objects.order_by("pk").values()) for model in (Sample, Run, Delivery)]

        before = snapshot()
        self.assertContains(self.upload(legacy), "Added 0 samples")
        self.assertContains(self.upload(catalog), "Added 0 samples")
        self.assertEqual(snapshot(), before)

    def test_conflicting_catalog_metadata_rolls_back_new_sample(self):
        catalog = FIXTURE.with_name("catalog.csv").read_bytes()
        self.assertContains(self.upload(catalog), "Added 2 samples")
        header, first = catalog.splitlines()[:2]
        conflict = first.replace(b",tissue,,", b",tissue,FF,")
        response = self.upload(b"\n".join([header, first.replace(b"S-0101", b"S-NEW"), conflict]))
        self.assertContains(response, "Row 3")
        self.assertFalse(Sample.objects.filter(legacy_id="S-NEW").exists())

    def test_conflicting_file_reference_rejects_enriched_row(self):
        catalog = FIXTURE.with_name("catalog.csv").read_bytes()
        self.assertContains(self.upload(catalog.replace(b"/R2.fastq.gz", b"/R1.fastq.gz")), "Row 2")
        self.assertFalse(Delivery.objects.exists())
