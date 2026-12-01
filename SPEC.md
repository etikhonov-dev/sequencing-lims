# Sample tracking · v1 acceptance contract

This retrospective specification records what a facility staff member can verify in the synthetic demo. The initial implementation is commit `ff8b6a2`.

| Staff question | Acceptance criterion |
| --- | --- |
| Can I reload yesterday's export? | Repeating a file preserves sample IDs, run links, row counts and recorded handoffs. A conflicting date rejects the entire file and identifies the offending row. |
| Where did this sample go? | Searching by sample or run opens a trace with registration, each completed run, manifest key, verification and recorded handoff. A sample can have several runs and a run can contain several samples. |
| Can I release this delivery? | A worker validates sample and run identity plus the manifest's file list. Only a verified delivery can acquire a staff handoff timestamp and operator. |
| Will the late manifest recover? | The first GET returns NoSuchKey. If the file arrives before the retry, the worker verifies it on attempt two without another staff action. Exhaustion, invalid content or a rejected retry publication must give staff a reason and a restart action. |
| Can another reviewer reproduce this? | GitHub Actions exercises both acceptance cases, starts the Compose demo and checks the seeded account's login page and the import summary. |

## Run and inspect

Build with `docker compose up --build -d`. Run the acceptance suite with `docker compose exec -e CELERY_QUEUE=sequencing-lims-tests web python manage.py test -v 2`. The [walkthrough](README.md) includes credentials for the loopback demo and the example CSV.

Django views enforce staff access and handle form submissions. The importer owns CSV validation and the PostgreSQL transaction. The Celery task owns the bounded retry policy. The storage adapter validates the S3 response. Tests in `tracking/tests/` exercise the public workflow against PostgreSQL, Redis and an S3 HTTP emulator.

A changing delivery state requires a conditional update tied to its current check. For example, a handoff updates only rows in the verified state. This preserves the first operator and timestamp across repeated submissions. The storage check verifies a manifest; physical file transfer, facility-specific APIs and production deployment require separate requirements.
