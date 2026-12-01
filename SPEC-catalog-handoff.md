# Sequencing dataset catalog and handoff

**Status — reviewed for implementation.** This is the next version of the [sample tracking demo](SPEC.md). The [acceptance contract](CONSTRAINTS.md) lists the evidence needed to call it complete.

## Staff decision

A facility staff member opens a completed run to answer “Which datasets can I hand over, and what is holding up the others?” They need to see the registered sample, what was sequenced, which files belong to it, and whether the receiving service has acknowledged the handoff. A bioinformatician receiving the dataset should be able to trace both reads back to the same sample and run.

GeneCore’s public submission form distinguishes sample type, application, sequencing mode and user-prepared libraries. GeneCore describes electronic FASTQ delivery. EMBL’s data-management guidance treats the two files from a paired-end experiment as one dataset and describes pre-filling registration with information supplied by GeneCore. These are the public precedents for the example. The release rules and receiver below are portfolio design choices. [Submission form](https://gc-registration.embl.org/) · [GeneCore FAQ](https://www.embl.org/groups/genomics/faqs/) · [EMBL dataset registration](https://www.embl.org/groups/modis/data-management/)

## Five-minute walkthrough

1. Import a synthetic legacy register. Open run **R-020** in a Django staff view. Samples **S-0101** and **S-0102** each have one paired-end bulk RNA-seq dataset. Search by either identifier to reach its trace.
2. Check both datasets. Each manifest names an R1 and an R2 object. Both objects exist for S-0101. For S-0102 the manifest exists, but its R2 object is absent. Show the missing role, its exact object key, and whether another check is scheduled.
3. Hand over S-0101. The receiver acknowledges the dataset. Its receipt, the staff user and the time appear on the trace. S-0102 remains held.
4. Add the missing synthetic R2 object during the retry window. Celery verifies S-0102 on the next attempt. It becomes ready for a staff handoff. Re-import the CSV and repeat the first handoff to demonstrate that identities and receipts survive replay.

## Data and interface

| Record | Meaning in this demo |
| --- | --- |
| Sample | Stable legacy ID, registration date and sample type. Record preservation such as FFPE when known. Display an unknown value explicitly. |
| Run | Stable run ID and completion date. Several samples can share a run, and a sample may appear in another run. |
| Dataset | One result per sample–run pair for this fixture. Carries a stable dataset ID, assay/application, library preparation method when known, and read layout. A second run for the same sample has its own dataset. |
| Files | For the paired-end fixture, two distinct S3 object references with explicit roles R1 and R2. The worker checks sample/run identity, role membership, and object existence. File contents are synthetic. |
| Handoff | A staff-initiated transfer of catalog metadata and object references. A receiver receipt distinguishes acceptance from local verification. |

**Receiver contract.** a local HTTP test service accepts `POST /datasets` with the stable dataset ID, sample ID, run ID, application, read layout, available sample/preparation metadata and the two role-labelled object references. It returns a receipt. Repeating an identical request returns the same receipt. Reusing the ID with a different payload yields a visible conflict. The receiver is an example of a central IT boundary. EMBL’s internal DMA protocol and credentials are outside the demo.

**Readiness rule.** A paired-end dataset needs an identified sample and run, a known application and read layout, a matching manifest, and both expected objects. Missing descriptive metadata is visible on the trace and travels as unknown. In particular, a missing preservation value alone does not impose a universal delivery hold. Scientific QC, data access permissions at a real facility, and decisions specific to an individual project remain with the facility.

## Migration and scope

The existing four-column export remains importable. It establishes registration and run membership. A documented enriched fixture supplies the assay, layout and expected file references for the walkthrough. Preserve existing database IDs and handoff history. Records without evidence of paired-end verification or a receiver receipt retain their recorded history and must not acquire either claim during migration.

Use the existing Django templates, PostgreSQL, Celery, Redis, S3-compatible emulator and GitHub Actions. Keep synthetic inputs and a local receiver so a reviewer can run the demo without an EMBL account. Workflow execution, batch launching, node restarts, clinical records and sequence-file transfer are outside this version.

## Decisions from spec review

- The enriched register supplies the expected key for each read role. The worker compares the manifest against those independent references, then checks the two objects in the configured bucket. The run page shows readiness, missing role and key, and retry status before staff act.
- A staff submission for a held dataset makes no receiver request. The first eligible submission saves the initiating operator, time and complete payload before sending. A lost response leaves the trace awaiting confirmation. A second operator can retry the identical payload. Acceptance records the receipt and acknowledgment time while preserving the original initiator.
- The receiver accepts one registration per dataset ID. It stores the complete payload, returns HTTP 201 for creation, 200 for identical replay and 409 for conflicting content. Optional metadata travels as JSON null. This interface is local to the demo.
- On upgrade, a prior manifest-only check remains part of the trace. An undelivered row requires a fresh paired-file check. A historically delivered row keeps its original operator and time and shows the absence of a receiver receipt.
