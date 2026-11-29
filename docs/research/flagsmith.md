# Flagsmith and alternatives research

Research date: 2026-11-28. Primary-source product descriptions are not proof that Heimdall has implemented or exercised them. [Local sandbox ledger](../flagsmith-contract.md) is the source for firsthand checks. The official documentation is current web content and must be checked against the pinned product version.

## What does self-hosted experimentation require?

### Takeaway

Native experimentation is beta and is documented for open-source self-hosted installations. Local Postgres-backed event storage is an evaluation path, not a production warehouse recommendation.

### Cited findings

- Enable `EXPERIMENTATION_ENABLED=true`; the documentation says experimentation has no edition restriction for self-hosting. The Flagsmith database option requires PostgreSQL and shares the database serving flags; the vendor warns it is for evaluation due to potential performance impact. [Self-hosting](https://docs.flagsmith.com/experimentation/self-hosting)
- Each environment has one warehouse connection and needs it before creating experiments. A separate self-hosted warehouse setup requires ingestion, Kafka and delivery services; cloud own-warehouse features have plan restrictions. [Connect warehouse](https://docs.flagsmith.com/experimentation/connect-a-warehouse), [PostgreSQL](https://docs.flagsmith.com/experimentation/connect-postgresql)
- For the local Flagsmith database, configure the SDK event base URL ending `/api/`; SDKs append their own `v1/events`. API base uses `/api/v1/`. SDKs otherwise default to cloud event collection. [Self-hosting](https://docs.flagsmith.com/experimentation/self-hosting), [experiment setup](https://docs.flagsmith.com/experimentation/set-up-with-a-coding-agent)
- Events older than 10 days or more than 24 hours in the future and batches above 2 MiB are rejected; docs state that Flagsmith does not delete events. [Self-hosting](https://docs.flagsmith.com/experimentation/self-hosting)
- The official local Compose guide warns that defaults use insecure secrets and are suitable for a local playground, not an exposed production instance. [Local setup](https://docs.flagsmith.com/getting-started/run-locally-with-a-coding-agent)

### Inferences

- Keep event storage and API URLs explicitly configured and prove warehouse connectivity before experiment work; production readiness needs its own warehouse and security review.

### Gaps

- Documentation does not establish compatibility or exact behavior for Heimdall's selected image, SDK and CLI combination; the local event path remains unverified.

## How do assignment, events and analysis work?

### Takeaway

The documented critical path is warehouse, multivariate flag with keyed treatment, metric, approved experiment start, same-identity exposure and conversion, then results refresh. Small demos can demonstrate wiring while remaining statistically inconclusive.

### Cited findings

- A flag's current value is control; an experiment requires a multivariate treatment and metric. A flag can participate in only one active experiment at a time. Rollout percentage selects participants; variation weights split those participants, with control receiving the remainder. [Create experiment](https://docs.flagsmith.com/experimentation/create-an-experiment)
- The official setup guide says variation keys are needed for exposures, `control` is reserved, and starting an experiment locks its flag and activates rollout. It documents metric, experiment and start operations and advises verifying each step. [Experiment setup](https://docs.flagsmith.com/experimentation/set-up-with-a-coding-agent)
- Python `flagsmith` version 6.3.0 or later is documented for experimentation. `get_experiment_flag` evaluates and records exposure at the actual experience boundary; ordinary evaluation can precede explicit exposure. Exposures and conversions must use the same identity. Conversion names must exactly match metric event names. [Run an experiment](https://docs.flagsmith.com/experimentation/run-an-experiment)
- SDK event buffers normally batch every 10 seconds. The Python documentation warns events buffered at interpreter exit are dropped and recommends `max_buffer_items=1` for short-lived scripts. [Run an experiment](https://docs.flagsmith.com/experimentation/run-an-experiment)
- Results compute on demand, with refresh at most every five minutes. A variation with fewer than 50 identities or, for occurrence metrics, fewer than five conversions shows “Collecting data”. Docs warn against acting on sample-ratio mismatch. [Analyse experiment](https://docs.flagsmith.com/experimentation/analyse-an-experiment)

### Inferences

- A 40-identity total demo cannot meet the documented 50-per-variation threshold; even 120 total does not guarantee 50 in each arm because allocation produces observed, not fixed, counts. Disclose pending or collecting status and do not inflate synthetic conversions.
- Separate staging experiment state from production rollout because starting the former locks the flag and does not establish an independently approved production deployment.

### Gaps

- Exact runtime event delivery, persistence, retry/flush semantics, results refresh behavior and production allocation/rollback for the chosen version remain to be verified in the approved disposable sandbox. The local ledger records introspected methods only, not successful native events.
- Thresholds describe current official documentation, not a demonstration of statistical power or practical significance. Sample size must follow the predeclared protocol and budget.

## How does the CLI support an independent skill?

### Takeaway

The published CLI reference and official experiment guide document a CLI v2 workflow, but individual commands and output options require testing against the pinned executable.

### Cited findings

- The official guide requires CLI v2+, describes explicit project/environment context, keyed variations, and `flagsmith api` for experiment operations; it states the Flagsmith MCP server cannot start experiments. [Experiment setup](https://docs.flagsmith.com/experimentation/set-up-with-a-coding-agent)
- The CLI exposes documented feature, environment and evaluation commands. Refer to each command's own reference before using `--json`, `--jq` or mutation options. [CLI reference](https://flagsmith.github.io/flagsmith-cli/)
- The local setup guide describes self-hosted authentication with an organisation API key and host-scoped credentials, not `flagsmith login`; such values must remain private. [Local setup](https://docs.flagsmith.com/getting-started/run-locally-with-a-coding-agent)

### Inferences

- Verify CLI context isolation and exact target before applying any independent skill mutation; require fresh human approval and a separate rollback proposal.

### Gaps

- CLI `v2.0.0` has been checksum-verified locally per the [ledger](../flagsmith-contract.md), but authentication, individual mutation syntax, readback and rollback were not exercised.

## What do public users and comparable products report?

### Takeaway

Public reviews give useful, non-representative signals about usability and operational pain; competitors demonstrate that experimentation, flag variants and guarded rollouts already exist, so Heimdall should substantiate its agent-release-specific contribution.

### Cited findings

- G2's public Flagsmith page showed 37 reviews when accessed; a September 2025 reviewer praised targeted rollouts and support while requesting more built-in analytics and experimentation. A March 2025 reviewer valued self-hosting and segmentation but wanted additional integrations. These are user opinions, not verified product benchmarks. [G2 reviews](https://www.g2.com/products/flagsmith/reviews)
- A Reddit commenter described a good experience with multiple environments; another described type safety as a pain point while disclosing they built a competing product. This is anecdotal and the second opinion has an explicit commercial conflict. [Reddit discussion](https://www.reddit.com/r/devops/comments/1jkr7dq/anyone_using_flagsmith/)
- PostHog documents flag-backed experiments with event metrics and Bayesian or frequentist analysis; LaunchDarkly documents experimentation and metric-based guarded rollouts. These are vendor descriptions, not an independent comparative evaluation. [PostHog](https://posthog.com/docs/experiments), [LaunchDarkly](https://launchdarkly.com/docs/guides/metrics/launchdarkly-metrics)
- Unleash documents weighted, sticky feature flag variants and per-environment strategies; its documentation says open-source code from v8 uses AGPLv3, earlier versions Apache 2.0, while official Docker images use Apache 2.0. Availability and license depend on the precise version and artifact. [Unleash concepts](https://docs.getunleash.io/concepts/feature-flags), [availability](https://docs.getunleash.io/support/availability)

### Inferences

- A useful differentiation hypothesis is immutable agent manifests, per-run provenance and human-approved release governance on top of real Flagsmith assignment; validate with users rather than claim uniqueness or demonstrated demand.
- Reviews predate or overlap evolving beta capabilities and are subject to selection bias, incentives and potential conflicts. They cannot establish current reliability or overall customer satisfaction.

### Gaps

- No independent, current, head-to-head performance, pricing, license or feature-completeness evaluation was performed; do not claim one product is superior or that Heimdall is novel without evidence.
