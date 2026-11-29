# W4 SDK and support runner

Goal: Implement scoped Python client and deterministic allowlisted support tools; pinned per-run manifest, actual Flagsmith identity assignment and correctly scoped native events. Join W1 spike; agree runtime response with W2 and harness seam with W5.

Constraints: Own `packages/sdk/, examples/support-agent/`. Read SPEC §§6–9, 15, AGENTS.md and frozen contracts. Work in isolated worktree; do not edit other owners’ files. Coordinate shared interfaces with lead. Commit scoped work and report commands, failures and blockers.

Acceptance criteria: SDK tests cover same identity, no preview/offline events, fallback, pinned config and scope; real sandbox SDK exposure and conversion path verified and reported.

Unresolved questions: Escalate unverified upstream behavior or missing contract details; do not invent endpoints, commands or evidence.
