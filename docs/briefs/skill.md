# W6 standalone skill

Goal: Implement portable CLI v2 skill and safety scripts independent of Heimdall; coordinate CLI version and disposable sandbox with W1. Prepare equivalent baseline/treatment benchmark with actual token evidence.

Constraints: Own `skills/flagsmith-agent-release/, benchmarks/skill/`. Read SPEC §§8, 13, 15, AGENTS.md and frozen contracts. Work in isolated worktree; do not edit other owners’ files. Coordinate shared interfaces with lead. Commit scoped work and report commands, failures and blockers.

Acceptance criteria: Validate metadata, inspect without mutation, enforce human approval and stale snapshots, verify sandbox mutation/rollback; report real token data or explicit blocker, never estimates as measured.

Unresolved questions: Escalate unverified upstream behavior or missing contract details; do not invent endpoints, commands or evidence.
