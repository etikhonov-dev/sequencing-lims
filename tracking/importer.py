import csv
import io
import re
from datetime import date

from django.db import transaction

from .models import Delivery, Run, Sample

HEADER = ["sample_id", "registered_on", "run_id", "completed_on"]
MAX_BYTES = 1024 * 1024
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")


def identifier(value):
    if not IDENTIFIER.fullmatch(value):
        raise ValueError("Invalid identifier. Use 1–64 letters, digits, hyphens or underscores.")
    return value


def dated_record(model, legacy_id, field, value):
    record, created = model.objects.get_or_create(legacy_id=identifier(legacy_id), defaults={field: value})
    if getattr(record, field) != value:
        raise ValueError(f"{legacy_id} already has a different date.")
    return record, created


@transaction.atomic
def import_csv(data):
    if len(data) > MAX_BYTES:
        raise ValueError("CSV exceeds the 1 MiB limit.")
    rows = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if next(rows, []) != HEADER:
        raise ValueError(f"Expected CSV header {','.join(HEADER)}.")
    samples = runs = deliveries = 0
    for row in rows:
        try:
            if len(row) != 4:
                raise ValueError("Expected four columns.")
            sample_id, registration, run_id, completion = row
            registered_on = date.fromisoformat(registration)
            sample, created = dated_record(Sample, sample_id, "registered_on", registered_on)
            samples += created
            if run_id or completion:
                completed_on = date.fromisoformat(completion)
                if completed_on < registered_on:
                    raise ValueError("Run predates registration.")
                run, created = dated_record(Run, run_id, "completed_on", completed_on)
                runs += created
                _, created = Delivery.objects.get_or_create(sample=sample, run=run)
                deliveries += created
        except ValueError as exc:
            raise ValueError(f"Row {rows.line_num}: {exc}") from exc
    return f"Added {samples} samples, {runs} runs and {deliveries} delivery records."
