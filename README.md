# Sequencing LIMS

A sequencing facility operator opens a completed run to decide which datasets can go to central IT. Each sample has its own file checks and delivery receipt. In the example below, one sample can leave the queue while its neighbour waits for a missing paired-end read.

![Staff view of run R-020, showing one ready dataset and one held for its missing R2 object](docs/run-handoff.png)

## Five-minute staff walkthrough

Start the demo with Docker Compose. All sample records and file contents are synthetic.

```sh
docker compose up --build -d
docker compose up --wait --wait-timeout 90 --no-deps web
```

Open [the local demo](http://localhost:8000) and choose **Enter local demo**. This signs you in as the sample register’s staff operator. For manual sign-in, use **operator** with password **local-demo**.

1. Open **R-020** from the register. Follow each dataset link and choose **Check dataset**. Refresh the run page. **S-0101** is ready even though its preservation is unknown. **S-0102** shows a scheduled retry and the exact missing R2 key.
2. Open **S-0101** and choose **Hand over dataset**. The trace shows the receiver receipt, the initiating operator and the acknowledgment time. **R-021** is a separate dataset for the same sample.
3. Supply the missing object with the command below. During the retry window, refresh **S-0102** to see it become ready. If its checks have already finished, choose **Restart check**. Staff still decide when to hand it over.

```sh
docker compose exec web python manage.py seed_demo --publish-late
```

4. Under **Import CSV** on the register, upload either bundled export again. The import summary reports zero new records. Open **R-020** and find the same dataset identifiers and receipt. [Legacy CSV](examples/legacy.csv) · [Enriched CSV](examples/catalog.csv)

## Data model and release rule

| Record | Identity | Evidence |
| --- | --- | --- |
| Sample | Legacy sample ID | Registration date, sample type and preservation. |
| Run | Legacy run ID | Completion date shared by the samples in that run. |
| Dataset | One delivery row per sample–run pair, with a reproducible public ID | Application, preparation, layout, expected R1/R2 keys, check attempts and time of successful pair verification. |
| Handoff | Frozen request and one receiver receipt per dataset ID | Initiator, initiation time and time the facility recorded the acknowledgment. |

The four-column CSV establishes sample and run membership. The enriched CSV supplies the catalog fields. Imports are atomic and preserve existing primary keys. Conflicts report the row and roll back the file. The legacy example includes a sample awaiting assignment. Unknown preservation and library preparation remain visible on the trace.

Celery reads the manifest from S3, checks the sample and run IDs, matches each role against its independently imported key, and checks that both objects exist. A missing object schedules up to two retries. Compose allows 20 seconds before the first retry and 40 before the second. A mismatched role or object blocks immediately. Staff can restart an exhausted check. The verification records object existence at check time. Transfer, content integrity and scientific QC are outside this demo.

The staff action sends catalog metadata and object references over HTTP to a local receiver that stands in for central IT. The receiver persists registrations in its own SQLite volume. First acceptance returns HTTP 201 and a receipt. Replaying the same content returns HTTP 200 and the original receipt. Conflicting content for the same ID returns HTTP 409. If acknowledgment is interrupted, another operator can retry the saved request and preserve the original initiator. Historical local handoffs retain their original attribution and are labelled separately. The application uses a demonstration protocol derived from the staff decision described in the [catalog spec](SPEC-catalog-handoff.md).

## Reproduce the acceptance tests

```sh
docker compose exec -e CELERY_QUEUE=sequencing-lims-tests web python manage.py test -v 2
```

Tests use a temporary PostgreSQL database, Redis, a real Celery worker, Moto over HTTP, and a local HTTP receiver. The walkthrough test starts from the same seed command as the staff demo. It releases one sample, restores its sibling’s missing R2, and checks that recovery leaves the handoff decision with staff. The receiver tests reproduce a lost acknowledgment and conflicting replay. [Acceptance contract](CONSTRAINTS.md) · [Walkthrough test](tracking/tests/test_walkthrough.py) · [GitHub Actions workflow](.github/workflows/checks.yml)

PostgreSQL and receiver volumes persist when the stack stops. Moto keeps objects in memory. Running the seed command restores the initial objects, and adding `--publish-late` also restores the late R2.
