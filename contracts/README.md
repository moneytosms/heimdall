# Shared implementation contracts

Lead owns this directory. Workers must request agreement before changes; examples are illustrative, not evidence of running services. SPEC §§6–7, 9 and 10 remain normative. All JSON is snake_case; unknown manifest fields are rejected. UUIDs, timestamps, release hashes and content digests are generated server-side. Release digests use the exact normalized Python JSON bytes specified in `api.md`; verify both implementations against `fixtures/release-digest.json`. Fixtures are synthetic and not measured results.

`release-manifest.schema.json` is the wire manifest, before server-generated metadata. It enforces baseline structural limits; backend also enforces unique skill names, configured model/profile allowlists, provider-compatible temperature, known tools, policy-specific bounds and content digests. These cannot be established solely by the schema. No secret values or executable code in manifests.

`api.md` defines routes, request and response examples, errors and auth boundaries. `sdk.md` defines run lifecycle and the W5 telemetry sink. `benchmark.md` defines job snapshots, worker persistence and report semantics. Changes require lead coordination and paired fixture updates.
