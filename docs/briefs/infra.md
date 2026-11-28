# W1 infrastructure

Goal: Prove pinned self-hosted Flagsmith experimentation first with W2/W4. Implement non-destructive setup, lifecycle, bootstrap, redacted doctor, smoke and command delegation. Respect port conflicts and persistence; isolate sandbox, no fake smoke. Provide sanitized verified version/call evidence to lead.

Constraints: Own `infrastructure/flagsmith/, compose.yaml, scripts/, Makefile`. Read SPEC §§4, 8, 14, 15, 16, AGENTS.md and frozen contracts. Work in isolated worktree; do not edit other owners’ files. Coordinate shared interfaces with lead. Commit scoped work and report commands, failures and blockers.

Acceptance criteria: Clean bootstrap and migration, connected warehouse, SDK event path, readback and rollback proof; make targets execute their specified behavior; persistence and failure tests pass. Do not claim unverified native results.

Unresolved questions: Escalate unverified upstream behavior or missing contract details; do not invent endpoints, commands or evidence.
