from django.conf import settings
from django.db import models


class Sample(models.Model):
    legacy_id = models.CharField(max_length=64, unique=True)
    registered_on = models.DateField()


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

    class Meta:
        constraints = [models.UniqueConstraint(fields=["sample", "run"], name="one_delivery_per_pair")]

    @property
    def manifest_key(self):
        return f"runs/{self.run.legacy_id}/{self.sample.legacy_id}/manifest.json"
