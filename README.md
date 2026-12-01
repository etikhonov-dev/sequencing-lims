# Sequencing LIMS

A staff dashboard for tracing a sample from a legacy register through sequencing and delivery. A sample can appear in several runs, and samples sharing a run can be handed off independently. The register, identifiers and manifests are synthetic.

![Staff register showing a delivered sample, a blocked manifest and an unassigned sample](docs/sample-register.png)

## Try the staff workflow

Start the local demo with Docker Compose.

```sh
docker compose up --build -d
```

Open [the sample register](http://localhost:8000) and sign in as **operator** with the local demo password **local-demo**. Only the web service publishes a host port, bound to loopback.

1. Open **Import legacy CSV** and upload [the bundled export](examples/legacy.csv). Setup has already loaded it. The import summary should report zero new samples, runs and delivery records.
2. Open **S-0101**. Under **R-020**, choose **Check manifest**, refresh the trace and choose **Record handoff**. The trace records the operator and UTC handoff time. The same sample's **R-021** delivery remains independent.
3. Open **S-0102** and check its manifest. The object is initially missing. Refresh to see the retry state. After three unsuccessful attempts the trace displays **Needs attention**, the object key and the last storage error.
4. To supply the missing manifest, run the command below. During the retry window the worker picks it up automatically. After retries are exhausted, choose **Restart check**.

```sh
docker compose exec web python manage.py seed_demo --publish-late
```

![Trace of a blocked sample showing the storage key, attempt count and reason](docs/manifest-trace.png)

## Import and delivery contracts

| Record | Identity | Behavior |
| --- | --- | --- |
| Sample | Unique legacy sample ID | Preserves its database ID and registration date across imports. A blank run leaves the sample awaiting assignment. |
| Run | Unique legacy run ID | Stores a completion date shared by all linked samples. |
| Delivery | Unique sample–run pair | Stores the manifest check, attempt count, verification time and staff handoff. |

The importer accepts a UTF-8 CSV of up to 1 MiB with the header in the bundled export. Identifiers are case-sensitive. Use ISO dates. A conflicting date, invalid row or run completed before registration rejects the whole file. Existing delivery state survives replay. A corrected legacy record requires reconciliation outside this importer.

The worker retrieves `runs/<run_id>/<sample_id>/manifest.json` over the S3 API. It validates both identifiers and a nonempty list of file names. A verified manifest permits a staff member to record that a handoff happened. The demo models this acknowledgement and does not transfer sequence files or contact a facility data-management service.

```json
{"sample_id": "S-0101", "run_id": "R-020", "files": ["S-0101_reads.fastq.gz"]}
```

Missing keys and transient storage errors trigger up to two Celery retries, after 5 and 10 seconds. An identifier mismatch blocks immediately. Each check has a new task ID so a superseded worker cannot overwrite a more recent check. Handoff uses a conditional database update so a repeated click preserves the original operator and timestamp.

## Reproduce the checks

[GitHub Actions runs](https://github.com/etikhonov-dev/sequencing-lims/actions/workflows/checks.yml) expose two named test steps. Both use PostgreSQL. The delivery tests start a live Celery worker, send messages through Redis and read objects from Moto's HTTP S3 emulator.

| Check | Evidence |
| --- | --- |
| [CSV replay](tracking/tests/test_import.py) | Uploads the same export twice through the staff view. Compares every field and primary key across 3 samples, 2 runs and 3 deliveries. Also checks conflicting-input rollback and staff access. |
| [S3 retry and handoff](tracking/tests/test_delivery.py) | Observes a missing object on attempt one, supplies the object, and waits for automatic verification on attempt two. Also exercises exhausted retries, wrong-sample rejection and double submission of a handoff. |

Run the suite against the Compose services. A separate queue keeps test messages with the test worker. Django creates a temporary PostgreSQL test database.

```sh
docker compose exec -e CELERY_QUEUE=sequencing-lims-tests web python manage.py test -v 2
```

The demo uses Python 3.12 and Django 5.2. The database volume persists when the stack stops. The object-store emulator is in memory. Running the seed command again restores the example manifests.
