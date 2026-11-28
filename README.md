# Heimdall

Experiment. Govern. Release. A self-hostable control plane for AI agent releases using Flagsmith. This repository is an initial scaffold: no application, stack or experiment is implemented yet.

Read [SPEC.md](SPEC.md), [contracts](contracts/README.md), [worker briefs](docs/briefs/README.md), and [Flagsmith verification status](docs/flagsmith-contract.md). Run `make help` for the command interface. Unimplemented commands fail explicitly. Docker Compose and a compatible Python, uv, Node and pnpm installation will be required by the workers' implementation. No credentials are required for scaffold checks.

The four intended demonstrations are native experimentation with actual LLM tasks, human-approved release inspection, self-hosted Flagsmith with Python SDK, and a standalone Flagsmith CLI skill. No outcomes have been measured yet. Submission deadline: November 29, 2026, 20:00 IST.
