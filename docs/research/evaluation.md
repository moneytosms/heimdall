# Agent evaluation and experiment interpretation

Researched 2026-11-28. Sources are primary documentation/research; implications below are recommendations, not test results.

## Agent evaluation

[Anthropic's agent eval research](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) describes tasks, trials, graders and multi-turn trajectories, and emphasizes checking that the evaluated agent/environment matches the deployed workflow. It recommends inspecting transcripts and calibrating graders, including for false positives and false negatives. Implication: retain sanitized tool and result traces, review some successes and failures, and test deterministic graders separately. A matching final answer alone need not prove the agent used required tools.

[Princeton's agent evaluation survey](https://citp.princeton.edu/sites/g/files/toruqf6781/files/documents/emerging-trends-paper.pdf) emphasizes documenting models, scaffolds, environments and budgets, and warns about direct and indirect evaluation leakage. Implication: isolate expected answers from all agent inputs/tools; version task generation, prompts, model and harness; protect held-out cases from tuning. Synthetic cases and mocked tools test a controlled task, not real customer performance.

## Flagsmith result interpretation

[Flagsmith analysis documentation](https://docs.flagsmith.com/experimentation/analyse-an-experiment) says results refresh on demand at most once every five minutes; fewer than 50 identities per variation or five conversions for occurrence metrics show collecting data. Users served multiple variants are quarantined; a sample ratio mismatch is a warning not to act. Therefore the SPEC's minimum of 40 total identities can demonstrate event plumbing but cannot meet that documented 50-per-variation display threshold. A 120-identity 50/50 target may still miss it by chance; never force assignments to satisfy the UI. Native results may remain pending and smaller samples do not establish superiority.

The same documentation describes Bayesian chance-to-be-best, credible intervals and a 95% win-probability recommendation. Do not relabel those figures as frequentist p-values or a guarantee; retain the upstream terminology and methodology. Predeclare sample size, exclusions and guardrails, report actual arm counts, fallback, failed runs and uncertainty. The day-zero proposed synthetic conversions are instrumentation checks, never task success measurements.

## Remaining checks

Confirm how the pinned server version handles delayed events, result refresh, duplicate identities and partial delivery in the disposable sandbox. No live experiment or statistical result was produced during this research.
