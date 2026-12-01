# Dataset handoff acceptance contract

**Reviewed acceptance criteria.** Baseline is the local demo at `54756eb`. That revision covered legacy import, manifest checks and a local handoff. The scenarios below define what the [catalog spec](SPEC-catalog-handoff.md) must demonstrate.

| Scenario | Passing observation | Executable checks |
| --- | --- | --- |
| Replay the import | Upload the legacy CSV twice. All sample and run primary keys, sample–run links, counts and prior handoff attribution match. Repeat with the enriched fixture and preserve dataset IDs and receipts. A conflicting row rolls back the full file. | [Import and replay](tracking/tests/test_import.py) |
| Find and inspect a dataset | A staff user can navigate from R-020 to both datasets and from S-0101 to each of its runs. The trace shows sample type, preservation, assay, library preparation, layout, and file roles, including unknown values. Anonymous and nonstaff users cannot release a dataset. | [Staff views](tracking/tests/test_catalog_ui.py) · [Access checks](tracking/tests/test_handoff.py) |
| Verify the complete pair | Through the S3 HTTP emulator, verify two distinct, correctly associated objects. A duplicate role, a repeated object reference, or a manifest for another sample blocks handoff. Swapping R1 and R2, substituting a sibling sample’s keys, or using the same sample’s keys from another run must also block. An otherwise complete dataset with unknown preservation stays eligible. | [Pair checks](tracking/tests/test_delivery.py) |
| Recover a missing mate | Seed both manifests and withhold only S-0102’s R2 object. Observe a real Celery worker record retry attempt one and the missing key. Add the object. Attempt two marks the dataset ready with zero manual rechecks and zero automatic handoffs. After exhaustion the trace shows the reason and a staff restart succeeds once the object arrives. | [Worker recovery and restart](tracking/tests/test_delivery.py) |
| Isolate the two samples | Before release the run page identifies the ready dataset and shows the held dataset’s missing role, key and scheduled retry. A direct staff submission for the held dataset makes zero receiver requests. While S-0102 is held, release S-0101. Only its payload reaches the test receiver. The payload identifies the sample, run, assay, layout, sample type, preservation and preparation (including explicit nulls), with exact bucket and key per role. The dashboard shows an accepted receipt for S-0101 and the missing key for S-0102. | [Two-sample walkthrough](tracking/tests/test_walkthrough.py) |
| Recover an interrupted handoff | Have the receiver accept the request, then lose the response. A repeat with the same dataset and payload yields one receiver record and the original receipt. Between attempts the trace shows unconfirmed handoff. Retry as a different operator and retain the original initiator, initiation time and payload. The acknowledgment time is recorded on confirmation. A conflicting payload leaves an actionable error. | [Interrupted response](tracking/tests/test_handoff.py) · [HTTP replay](tracking/tests/test_receiver.py) |
| Preserve historical evidence | Upgrade legacy records containing both pending and delivered rows. Sample IDs, links, operator and handoff timestamps survive. Historical rows with no receipt or read-role evidence show that explicitly. | [Upgrade from the original schema](tracking/tests/test_catalog_migration.py) |

## Verification

Run the acceptance suite against PostgreSQL, Redis and the S3 emulator. Exercise the receiver across its HTTP boundary. Use the existing GitHub Actions workflow to surface the CSV replay and Celery recovery checks and exercise the documented Compose startup. The reviewer walkthrough should expose the same statuses as the integration tests. A passing manifest-only check cannot stand in for the missing-R2 scenario.

```sh
docker compose up --build -d
docker compose exec -e CELERY_QUEUE=sequencing-lims-tests web python manage.py test -v 2
```

Record the exact hosted run used as release evidence. Before claiming the catalog works, show the paired-end failure and recovery, an acknowledged handoff, and replay in that revision. See the [baseline workflow](.github/workflows/checks.yml) and [existing tests](tracking/tests/).
