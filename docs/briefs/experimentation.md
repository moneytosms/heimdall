# W5 experiments

Goal: Implement dataset and deterministic evaluator, bounded paired offline and native-assigned online runner, real measured reports. Agree job and persistence interface with W2 and runner interface with W4; never alter backend migrations.

Constraints: Own `experiments/ only`. Read SPEC §§6–7, 9, 15, AGENTS.md and frozen contracts. Work in isolated worktree; do not edit other owners’ files. Coordinate shared interfaces with lead. Commit scoped work and report commands, failures and blockers.

Acceptance criteria: Tests cover withheld expected data, scoring, failures, budget, online assignment, conversion and incomplete jobs; real LLM runs only after explicit budget approval, record actual outputs and limitations.

Unresolved questions: Escalate unverified upstream behavior or missing contract details; do not invent endpoints, commands or evidence.
