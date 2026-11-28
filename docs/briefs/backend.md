# W2 backend

Goal: Implement releases, scoped runtime, DB jobs, policies, exact-hash operator approval, serialized operations with readback and constrained Inspector. Coordinate runtime/job envelope and upstream adapter with W4/W5; supply spike support to W1.

Constraints: Own `backend/ only, including migrations`. Read SPEC §§6–8, 10–11, 15, AGENTS.md and frozen contracts. Work in isolated worktree; do not edit other owners’ files. Coordinate shared interfaces with lead. Commit scoped work and report commands, failures and blockers.

Acceptance criteria: Deterministic API, policy, stale approval, partial failure, auth and Inspector tests pass; no mutation without explicit approval, no arbitrary Inspector tools; migrations work.

Unresolved questions: Escalate unverified upstream behavior or missing contract details; do not invent endpoints, commands or evidence.
