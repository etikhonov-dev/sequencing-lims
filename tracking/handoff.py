"""Submit verified catalog metadata across the demo receiver's HTTP boundary."""
import http.client
import json
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .models import Delivery


def catalog_payload(delivery):
    return {
        "dataset_id": delivery.dataset_id,
        "sample_id": delivery.sample.legacy_id,
        "run_id": delivery.run.legacy_id,
        "sample_type": delivery.sample.sample_type or None,
        "preservation": delivery.sample.preservation or None,
        "application": delivery.application,
        "library_prep": delivery.library_prep or None,
        "read_layout": delivery.read_layout,
        "files": [
            {"role": "R1", "bucket": delivery.verified_bucket, "key": delivery.r1_key},
            {"role": "R2", "bucket": delivery.verified_bucket, "key": delivery.r2_key},
        ],
    }


def send_registration(payload):
    url = urlsplit(settings.RECEIVER_URL)
    conn = http.client.HTTPConnection(url.hostname, url.port, timeout=4)
    try:
        conn.request("POST", url.path, body=json.dumps(payload).encode(),
                     headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status == 409:
            raise ValueError("Receiver conflict. Reconcile this dataset ID and payload with the receiver.")
        if response.status == 400:
            raise ValueError("Receiver rejected this registration. Reconcile its catalog fields with central IT.")
        if response.status not in (200, 201):
            raise OSError("Unexpected HTTP status")
        # A partial response, including one truncated after commit, needs a safe replay.
        declared_size = response.length
        body = response.read(4097)
        if declared_size is not None and declared_size != len(body):
            raise OSError("Incomplete receiver response")
        if len(body) > 4096:
            raise OSError("Oversize receiver response")
        try:
            result = json.loads(body)
        except (ValueError, RecursionError) as exc:
            raise OSError("Unreadable receiver response") from exc
        if not isinstance(result, dict) or result.get("dataset_id") != payload["dataset_id"]:
            raise OSError("Receipt does not identify this dataset")
        receipt = result.get("receipt")
        if not isinstance(receipt, str) or not receipt.strip() or len(receipt) > 128:
            raise OSError("Invalid receiver receipt")
        return receipt
    finally:
        conn.close()


def release_dataset(pk, operator):
    # Commit the immutable request before I/O, so a crash after receiver acceptance is recoverable.
    with transaction.atomic():
        delivery = get_object_or_404(Delivery.objects.select_for_update(of=("self",))
                                     .select_related("sample", "run"), pk=pk)
        sample_id = delivery.sample.legacy_id
        if delivery.state == "delivered":
            return sample_id, "Handoff already recorded."
        if not delivery.can_handoff:
            return sample_id, "Handoff requires verification of both read files."
        if delivery.handoff_payload is None:
            delivery.handoff_payload = catalog_payload(delivery)
            delivery.initiated_by = operator
            delivery.initiated_at = timezone.now()
            delivery.save(update_fields=["handoff_payload", "initiated_by", "initiated_at"])

    awaiting = Delivery.objects.filter(pk=pk, state="verified", receipt="")
    try:
        receipt = send_registration(delivery.handoff_payload)
    except (http.client.HTTPException, OSError):
        note = "Receipt unconfirmed. Retry handoff to recover the receiver acknowledgment."
    except ValueError as exc:
        note = str(exc)
    else:
        awaiting.update(state="delivered", receipt=receipt, delivered_at=timezone.now(),
                        delivered_by_id=delivery.initiated_by_id, note="")
        return sample_id, "Receiver accepted the dataset."
    if awaiting.update(note=note):
        return sample_id, note
    return sample_id, "Handoff already recorded."
