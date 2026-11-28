# Verified CLI contract

The skill is pinned to Flagsmith CLI `v2.0.0`. On 2026-11-28, the local binary reported `flagsmith version v2.0.0`; its `--help` output and the tagged upstream source `Flagsmith/flagsmith-cli` commit `8efdce3` were checked. The source tests define the curated JSON shapes used by the scripts.

The CLI remains an operator prerequisite; the skill does not install or update system tools. The official repository documents this pinned installer command:

```bash
curl -fsSL https://get.flagsmith.com | sh -s -- --version v2.0.0 --no-modify-path
```

## Read-only commands used

- `flagsmith environment get <environment> --jq '{id:.id,name:.name,project:.project}'` resolves the selected environment without emitting its API key.
- `flagsmith feature get <feature> --json` returns `id`, `name`, `type`, `default_value`, and keyed variants with their IDs and values.
- `flagsmith flag get <feature> --json` returns environment state and environment-specific variant weights. Its JSON includes `feature`, `type`, `enabled`, `value`, override counts, and variants (`id`, `key`, `value`, `weight`).
- `flagsmith api api/v1/environments/<environment-key>/experiments/ --jq '<filter>'` reads an experiment from the environment's collection. CLI `api` defaults to GET; the script filters by numeric experiment ID and keeps only status and flag binding fields.
- `flagsmith api api/v1/environments/<environment-key>/experiments/<id>/results/ --jq '<filter>'` reads native results (`as_of`, refresh/error timestamps, `is_final`, `payload`).
- `flagsmith evaluate <feature> --identity <synthetic-id> --json` evaluates a transient identity. The script omits `--persist` and accepts only the approved control or candidate UUID.

## One supported mutation

The only write is `flagsmith flag update <feature> --weight <key>=<percent> --yes`. CLI v2.0.0 documents keyed variant weights. Its tagged source treats `control` as the flag's own value and serves whatever percentage variants leave unallocated to that value. The planner supports exactly one keyed candidate, so a 10% candidate weight means 90% control.

The `--yes` flag is used only after the script checks the externally approved proposal hash and a fresh state fingerprint. The coding agent must obtain a real operator response before invoking `apply`; a hash argument alone is not proof of consent.

## Experiment endpoints

Flagsmith's [experiment setup guide](https://docs.flagsmith.com/experimentation/set-up-with-a-coding-agent) documents the environment experiment collection, start endpoint, and per-experiment results endpoint. The pinned self-hosted source at `Flagsmith/flagsmith` `v2.295.2` / `5369ece3` confirms the collection supports list/retrieve and the experiment object exposes `status`, `feature.id`, and `feature.initial_value`; the results serializer exposes `is_final` and `payload`. The skill only reads these endpoints. It does not use the start, pause, complete, refresh, or rollout endpoints.

## References

- [Flagsmith CLI v2 command reference](https://flagsmith.github.io/flagsmith-cli/)
- [Flagsmith CLI v2.0.0 release](https://github.com/Flagsmith/flagsmith-cli/releases/tag/v2.0.0)
- [Experiment setup guide](https://docs.flagsmith.com/experimentation/set-up-with-a-coding-agent)
- [Management API overview](https://docs.flagsmith.com/integrating-with-flagsmith/flagsmith-api-overview/management-api)
