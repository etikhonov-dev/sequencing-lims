from botocore.exceptions import BotoCoreError, ClientError, ConnectionError, HTTPClientError
from celery import shared_task
from celery.exceptions import Reject
from django.conf import settings
from django.utils import timezone

from .models import Delivery
from .storage import MissingRead, validate_manifest


@shared_task(bind=True, max_retries=2)
def check_manifest(self, delivery_id):
    # A new staff request supersedes older messages. Terminal rows ignore redelivery.
    active = Delivery.objects.filter(pk=delivery_id, check_id=self.request.id,
                                     state__in=["queued", "retrying"])
    delivery = active.select_related("run", "sample").first()
    if delivery is None:
        return
    attempts = self.request.retries + 1
    try:
        bucket = validate_manifest(delivery)
    except (ValueError, ClientError, BotoCoreError, RecursionError) as exc:
        transient = isinstance(exc, (MissingRead, ConnectionError, HTTPClientError))
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        if isinstance(exc, ClientError):
            reason = exc.response["Error"]["Code"]
            status = exc.response["ResponseMetadata"]["HTTPStatusCode"]
            transient = reason in {"NoSuchKey", "SlowDown", "RequestTimeout"} or status >= 500 or status == 429
        if transient and self.request.retries < self.max_retries:
            if active.update(state="retrying", note=reason, attempts=attempts):
                try:
                    raise self.retry(exc=exc, countdown=settings.MANIFEST_RETRY_DELAY * attempts)
                except Reject:
                    active.update(state="blocked", note="Retry queue unavailable. Restart the check.")
                    raise
            return
        active.update(state="blocked", note=reason[:240], attempts=attempts)
        return
    checked_at = timezone.now()
    active.update(state="verified", verified_at=checked_at, pair_verified_at=checked_at,
                  verified_bucket=bucket, note="", attempts=attempts)
