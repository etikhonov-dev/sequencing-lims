# Working on sequencing-lims

Use [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills) for changes to this project. The installed Codex plugin exposes its skills under the `agent-skills:` namespace.

- Read the [original demo](SPEC.md), [catalog spec](SPEC-catalog-handoff.md) and [catalog acceptance contract](CONSTRAINTS.md) before changing this workflow. For a new workflow, use `agent-skills:spec-driven-development` and review the proposed acceptance criteria before implementation.
- Use `agent-skills:test-driven-development` for behavior changes. Reproduce the failure through a Django view or a worker where feasible, observe the failure, then run the same check after the fix.
- Use `agent-skills:code-review-and-quality` to review replay, transaction rollback, stale worker messages and handoff attribution. Check an important assertion by temporarily mutating the guard in a disposable checkout.
- For workflow changes, use `agent-skills:ci-cd-and-automation`. Inspect the actual GitHub Actions run and the Compose smoke test before describing the demo as verified.

Run commands and service details are in the [README](README.md).
