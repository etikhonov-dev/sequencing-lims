from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from tracking.models import Delivery, Run, Sample


class CatalogUITests(TestCase):
    def setUp(self):
        self.operator = get_user_model().objects.create_user('operator', is_staff=True)
        self.client.force_login(self.operator)
        self.run = Run.objects.create(legacy_id='R-020', completed_on='2026-10-02')
        self.sample = Sample.objects.create(legacy_id='S-0101', registered_on='2026-10-01')
        self.delivery = Delivery.objects.create(sample=self.sample, run=self.run)

    def test_staff_can_open_run_from_register_and_follow_each_dataset_to_its_trace(self):
        self.assertContains(self.client.get('/', {'q': 'R-020'}), 'href="/runs/R-020/"')
        second = Sample.objects.create(legacy_id='S-0102', registered_on='2026-10-01')
        missing_key = 'runs/R-020/S-0102/R2.fastq.gz'
        held = Delivery.objects.create(run=self.run, sample=second, state='retrying',
                                       note=f'Missing R2 object {missing_key}', attempts=1)
        self.delivery.state = 'verified'
        self.delivery.application = 'bulk RNA-seq'
        self.delivery.read_layout = 'paired-end'
        self.delivery.r1_key = 'runs/R-020/S-0101/R1.fastq.gz'
        self.delivery.r2_key = 'runs/R-020/S-0101/R2.fastq.gz'
        self.delivery.pair_verified_at = timezone.now()
        self.delivery.verified_bucket = 'example-reads'
        self.delivery.save()
        page = self.client.get(reverse('run', args=['R-020']))
        for item in (self.delivery, held):
            target = f'/samples/{item.sample.legacy_id}/#dataset-{item.pk}'
            self.assertContains(page, f'href="{target}"')
            self.assertContains(self.client.get(target), f'id="dataset-{item.pk}"')
        for text in ('DS:R-020:S-0101', 'DS:R-020:S-0102', 'Ready for handoff', 'Retry scheduled', missing_key):
            self.assertContains(page, text)
        self.assertNotContains(self.client.get('/samples/S-0102/'), f'/deliveries/{held.pk}/release/')

    def test_trace_exposes_metadata_checks_and_receiver_receipt(self):
        Sample.objects.filter(pk=self.sample.pk).update(sample_type='RNA', preservation='')
        now = timezone.now()
        Delivery.objects.filter(pk=self.delivery.pk).update(
            application='bulk RNA-seq', library_prep='user-prepared', read_layout='paired-end',
            r1_key='reads/mate-one.fq', r2_key='reads/mate-two.fq', pair_verified_at=now,
            verified_bucket='example-reads',
            state='delivered', receipt='receipt-4242', delivered_by=self.operator, delivered_at=now,
            initiated_by=self.operator, initiated_at=now,
        )
        page = self.client.get('/samples/S-0101/')
        self.assertContains(page, '<dt>Preservation</dt><dd>Unknown</dd>', html=True)
        for text in ('RNA', 'Preservation', 'Unknown', 'bulk RNA-seq', 'user-prepared', 'paired-end',
                     'example-reads', 'R1', 'reads/mate-one.fq', 'R2', 'reads/mate-two.fq', 'Pair verified',
                     'Accepted by receiver', 'receipt-4242', 'Handoff initiated', 'operator', 'UTC'):
            self.assertContains(page, text)
        for path in ('/', '/runs/R-020/'):
            self.assertContains(self.client.get(path), 'receipt-4242')

    def test_historical_delivery_shows_only_recorded_evidence(self):
        now = timezone.now()
        Delivery.objects.filter(pk=self.delivery.pk).update(
            state='delivered', verified_at=now, delivered_at=now, delivered_by=self.operator)
        page = self.client.get('/samples/S-0101/')
        for text in ('Historical local handoff', 'Manifest verified', 'No pair verification recorded',
                     'No receiver receipt recorded', 'operator'):
            self.assertContains(page, text)
        self.assertNotContains(page, 'Accepted by receiver')
        self.assertNotContains(page, f'/deliveries/{self.delivery.pk}/release/')

    def test_staff_can_distinguish_exhausted_retries_from_an_active_retry(self):
        Delivery.objects.filter(pk=self.delivery.pk).update(
            state='blocked', note='Missing R2 object reads/mate-two.fq', attempts=3)
        for path in ('/runs/R-020/', '/samples/S-0101/'):
            page = self.client.get(path)
            self.assertContains(page, 'No retry scheduled')
            self.assertContains(page, 'reads/mate-two.fq')
        self.assertContains(page, 'Restart check')

    def test_unconfirmed_handoff_can_be_retried_with_initiating_user_visible(self):
        now = timezone.now()
        Delivery.objects.filter(pk=self.delivery.pk).update(
            state='verified', pair_verified_at=now, verified_bucket='example-reads',
            initiated_by=self.operator, initiated_at=now,
            note='Receiver response timed out.')
        page = self.client.get('/samples/S-0101/')
        for text in ('Awaiting receiver receipt', 'Retry handoff', 'operator', 'Receiver response timed out.'):
            self.assertContains(page, text)
        self.assertNotContains(page, 'Accepted by receiver')

    def test_run_requires_staff_access(self):
        self.client.logout()
        self.assertRedirects(self.client.get('/runs/R-020/'), '/login/?next=/runs/R-020/')
        self.client.force_login(get_user_model().objects.create_user('visitor'))
        self.assertEqual(self.client.get('/runs/R-020/').status_code, 403)
