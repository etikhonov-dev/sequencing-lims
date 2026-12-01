import csv
import io
import re
from datetime import date

from django.db import connection, transaction

from .models import Delivery, Run, Sample

HEADER = ["sample_id", "registered_on", "run_id", "completed_on"]
SAMPLE_FIELDS = ["sample_type", "preservation"]
DATASET_FIELDS = ["application", "library_prep", "read_layout", "r1_key", "r2_key"]
CATALOG_HEADER = HEADER + SAMPLE_FIELDS + DATASET_FIELDS
MAX_BYTES = 1024 * 1024
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")


def identifier(value):
    if not IDENTIFIER.fullmatch(value):
        raise ValueError("Invalid identifier. Use 1–64 letters, digits, hyphens or underscores.")
    return value


def dated_record(model, legacy_id, field, value):
    record, created = model.objects.select_for_update().get_or_create(legacy_id=identifier(legacy_id), defaults={field: value})
    if getattr(record, field) != value:
        raise ValueError(f"{legacy_id} already has a different date.")
    return record, created


def set_metadata(record, values, immutable):
    changed = []
    for field, value in values.items():
        limit = record._meta.get_field(field).max_length
        if len(value) > limit or "\x00" in value or value != value.strip():
            raise ValueError(f"Invalid {field}. Use up to {limit} characters without surrounding whitespace.")
        if getattr(record, field) != value:
            if immutable:
                raise ValueError(f"Existing {field} conflicts with this catalog row.")
            setattr(record, field, value)
            changed.append(field)
    if changed:
        record.save(update_fields=changed)


def enrich(sample, dataset, row):
    if not row["application"] or row["read_layout"] != "paired-end":
        raise ValueError("Provide an application and paired-end read layout.")
    directory = f"runs/{dataset.run.legacy_id}/{sample.legacy_id}/"
    keys = [row["r1_key"], row["r2_key"]]
    if keys[0] == keys[1] or any(not key.startswith(directory) or key in (directory, dataset.manifest_key) for key in keys):
        raise ValueError("Provide distinct R1 and R2 object keys in this sample and run directory.")
    # The sample is locked for the whole import. An explicit unknown in its first
    # enriched record is part of the catalog, including when a later run is added.
    cataloged = sample.deliveries.exclude(read_layout="").exists()
    set_metadata(sample, {k: row[k] for k in SAMPLE_FIELDS}, immutable=cataloged)
    set_metadata(dataset, {k: row[k] for k in DATASET_FIELDS}, immutable=bool(dataset.read_layout))


@transaction.atomic
def import_csv(data):
    if len(data) > MAX_BYTES:
        raise ValueError("CSV exceeds the 1 MiB limit.")
    rows = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    header = next(rows, [])
    if header not in (HEADER, CATALOG_HEADER):
        raise ValueError("Expected the header of the legacy register or enriched catalog CSV.")
    # Staff imports are small. Serialize whole files so reversed row order cannot
    # deadlock concurrent replays. PostgreSQL releases this lock on commit or rollback.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext('tracking.import_csv'))")
    samples = runs = deliveries = 0
    for row in rows:
        try:
            if len(row) != len(header):
                raise ValueError(f"Expected {len(header)} columns.")
            sample_id, registration, run_id, completion = row[:4]
            registered_on = date.fromisoformat(registration)
            sample, created = dated_record(Sample, sample_id, "registered_on", registered_on)
            samples += created
            if run_id or completion or header == CATALOG_HEADER:
                completed_on = date.fromisoformat(completion)
                if completed_on < registered_on:
                    raise ValueError("Run predates registration.")
                run, created = dated_record(Run, run_id, "completed_on", completed_on)
                runs += created
                dataset, created = Delivery.objects.select_for_update().get_or_create(sample=sample, run=run)
                if header == CATALOG_HEADER:
                    enrich(sample, dataset, dict(zip(header, row)))
                deliveries += created
        except ValueError as exc:
            raise ValueError(f"Row {rows.line_num}: {exc}") from exc
    return f"Added {samples} samples, {runs} runs and {deliveries} delivery records."
