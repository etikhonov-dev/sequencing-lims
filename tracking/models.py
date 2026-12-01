from django.conf import settings
from django.db import models


class Sample(models.Model):
    legacy_id = models.CharField(max_length=64, unique=True)
    registered_on = models.DateField()
    sample_type = models.CharField(max_length=100, blank=True)
    preservation = models.CharField(max_length=100, blank=True)


class Run(models.Model):
    legacy_id = models.CharField(max_length=64, unique=True)
    completed_on = models.DateField()


class Delivery(models.Model):
    class State(models.TextChoices):
        PENDING = "pending", "Awaiting check"
        QUEUED = "queued", "Check queued"
        RETRYING = "retrying", "Retry scheduled"
        BLOCKED = "blocked", "Needs attention"
        VERIFIED = "verified", "Ready for handoff"
        DELIVERED = "delivered", "Delivered"

    sample = models.ForeignKey(Sample, related_name="deliveries", on_delete=models.PROTECT)
    run = models.ForeignKey(Run, related_name="deliveries", on_delete=models.PROTECT)
    state = models.CharField(max_length=12, choices=State, default=State.PENDING)
    check_id = models.UUIDField(null=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    note = models.CharField(max_length=240, blank=True)
    verified_at = models.DateTimeField(null=True)
    delivered_at = models.DateTimeField(null=True)
    delivered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)

    application = models.CharField(max_length=100, blank=True)
    library_prep = models.CharField(max_length=100, blank=True)
    read_layout = models.CharField(max_length=24, blank=True)
    r1_key = models.CharField(max_length=200, blank=True)
    r2_key = models.CharField(max_length=200, blank=True)
    pair_verified_at = models.DateTimeField(null=True)
    verified_bucket = models.CharField(max_length=63, blank=True)
    receipt = models.CharField(max_length=128, blank=True)
    handoff_payload = models.JSONField(null=True)
    initiated_at = models.DateTimeField(null=True)
    initiated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT,
                                     related_name="+")

    @property
    def dataset_id(self):
        return f"DS:{self.run.legacy_id}:{self.sample.legacy_id}"

    @property
    def can_handoff(self):
        return self.state == self.State.VERIFIED and bool(self.pair_verified_at and self.verified_bucket)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["sample", "run"], name="one_delivery_per_pair")]

    @property
    def manifest_key(self):
        return f"runs/{self.run.legacy_id}/{self.sample.legacy_id}/manifest.json"
