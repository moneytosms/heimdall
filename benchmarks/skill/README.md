# Standalone Flagsmith skill benchmark

This benchmark measures the independent CLI skill in `skills/flagsmith-agent-release/`, not the support-agent experiment.

## Method

Run the same release task with the same agent, model/version, base prompt, Flagsmith CLI version, tool set, token budget, and normalized starting flag/experiment state. Use isolated equivalent disposable sandboxes and reset state between runs. Record randomized arm order. Baseline has normal CLI/docs access and no skill; treatment loads the exact skill hash emitted by this harness. A human approves each exact proposal separately.

Each pair records the same starting-state digest and distinct sandbox IDs. At least one complete pair is required; target three if approved budget and time allow. Failed attempts remain in results. A run is successful only with correct flag/weights, confirmed target, approved proposal, rollback snapshot, verified readback and rollback, and zero unauthorized changes.

Token counts must come from actual provider or agent usage logs. Each run points to a sanitized normalized usage JSON record containing the reported model and input/output/token counts, the source log SHA-256, wall time, and tool-call count. The harness hashes this record and requires every count and model to match the comparison entry. An operator must verify that the source-log hash and normalized record came from the real provider/agent log; the harness cannot authenticate a provider export. It does not copy or print source logs. Estimated counts, missing records, mismatched hashes, and `.env*` inputs fail the evidence gate. Cached-input and reasoning counts are recorded as metadata and are not added twice to input/output totals.

## Run the evidence gate

After separately authorizing the equivalent sandbox mutations and any live model spend, prepare an evidence JSON file following [input.schema.json](input.schema.json). Keep sanitized usage logs beside it, outside the repository when appropriate. Then run:

```bash
python3 benchmarks/skill/compare.py \
  --input /path/to/real-runs.json \
  --output-dir benchmarks/skill/results
```

The command does not run an agent, call Flagsmith, or spend tokens. It writes `results/report.json` and `results/report.md` only after every run passes validation. It refuses to overwrite existing reports. Run it only with real evidence; unit tests use temporary synthetic fixtures and never write benchmark reports.

`make benchmark-skill` should pass `EVIDENCE=/path/to/real-runs.json` to this validator. Without `EVIDENCE`, fail closed and explain that real runs are required.

## Evidence fields

The schema records task and base-prompt hashes; provider, model and version; CLI version; tool-set hash; budget; treatment skill hash; per-pair random order and starting-state hash; per-run success evidence, approval/proposal hashes, actual usage counts and log hashes, tool calls, wall time, and failure category. It does not require raw prompts or raw model logs in the repository.

Each `token_usage.evidence_file` is a relative path to a sanitized record matching the `usageEvidence` schema in [input.schema.json](input.schema.json). `source_log_sha256` comes from the actual agent/provider log; the report carries both the normalized record hash and source-log hash.

The report shows observed token totals, success rates, tool calls and wall time. It is descriptive and does not claim statistical significance or broad generalization.
