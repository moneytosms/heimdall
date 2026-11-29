# Free model providers and LiteLLM

Research date: 2026-11-28. Official public documentation only; availability, pricing, privacy terms and quotas can change by account, region, model and date. No accounts, keys, paid calls or subscriptions were accessed or changed. A hosted chat subscription does not by itself establish API access, API quota or permission to bypass provider restrictions.

## Candidate providers

| Option | Documented fit and constraints | Privacy and cost caveats |
|---|---|---|
| Groq | Provides a free tier, an OpenAI-compatible interface and model-specific local tool calling. Groq calls its compatibility partial and lists unsupported fields. Its structured output docs say tool use and streaming cannot currently be used together with Structured Outputs; test separate tool and final response phases for the selected model. [Billing](https://console.groq.com/docs/billing-faqs), [compatibility](https://console.groq.com/docs/openai), [tools](https://console.groq.com/docs/tool-use/overview), [structured outputs](https://console.groq.com/docs/structured-outputs) | Limits apply per organisation; inspect the actual account limits and model availability. The publicly visible table says it reflects Developer-plan base limits, not free-tier limits. Provider states inference customer data is not retained by default, with exceptions for reliability/abuse and features requiring application state; review actual controls and terms. [Limits](https://console.groq.com/docs/rate-limits), [data](https://console.groq.com/docs/your-data) |
| Gemini Developer API | Selected models have free input/output tokens; Google provides an OpenAI-compatible endpoint. Free-tier content may be used to improve products, subject to applicable terms; do not send personal, sensitive or real customer data. [Pricing](https://ai.google.dev/gemini-api/docs/pricing), [compatibility](https://ai.google.dev/gemini-api/docs/openai) | Requests, input-token throughput and daily limits apply per project, not per key; daily quota resets at midnight Pacific time. Check actual model/account limits in AI Studio. Model support and quota are not a promise that the desired experiment fits. [Limits](https://ai.google.dev/gemini-api/docs/rate-limits) |
| OpenRouter free variants | Lists free variants and an OpenAI-compatible API. As documented, `:free` variants generally have 20 requests/min and 50 requests/day without credit purchase; increased quota requires qualifying purchased credits. Failed requests count. [Free models](https://openrouter.ai/collections/free-models/), [pricing](https://openrouter.ai/pricing) | Provider policies differ; review the selected model and provider's current privacy policy. Automatic `openrouter/free` chooses from available free models, making a fixed-model comparison invalid unless separated by model and predeclared. [Provider logging](https://openrouter.ai/docs/guides/privacy/provider-logging), [free router](https://openrouter.ai/openrouter/free) |
| Local Ollama | Documents an OpenAI API subset and local model execution; provider API inference charges can be avoided when actually running locally. Model/tool/schema support must be tested for the chosen model and machine. [OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility), [tool calling](https://docs.ollama.com/capabilities/tool-calling) | Local compute, electricity, model download and time are not free; do not confuse local execution with Ollama's separate cloud endpoint. Hardware and concurrency could prevent a timely run. |

These are potential candidates, not verified working choices. Neither a free tier nor an OpenAI-compatible endpoint guarantees tool calling, JSON schema support, deterministic model versions, quota sufficient for a benchmark or zero cost on an account with billing enabled. Check the actual provider/model and request fields in a small, explicitly authorized preflight.

## LiteLLM evaluation

LiteLLM offers a Python SDK and an optional separate gateway with OpenAI-format translation, routing, fallbacks, budgets and tracking. That may help later for multiple non-compatible providers, but the present SPEC excludes new frameworks, model proxies and microservices without lead approval; Groq, Gemini and OpenRouter already document compatible endpoints for the existing OpenAI client. Do not add LiteLLM solely to access a free model. [SDK](https://docs.litellm.ai/docs/python_sdk), [gateway](https://docs.litellm.ai/docs/simple_proxy/), [SPEC](../../SPEC.md)

Automatic fallback can switch model/provider and retries may trigger extra attempts; either can contaminate arm comparison and incur unexpected cost. If a future approved use introduces it, pin and validate versions, disable unplanned cross-model fallbacks and retries after ambiguous completion, log actual provider/model, enforce independent call/token/spend ceilings and test behavior. Budget enforcement is not a substitute for provider-side limits; LiteLLM documents circumstances where recorded or cached spend can lag enforcement. [Router reliability](https://docs.litellm.ai/docs/router/learn/reliability), [budget documentation](https://docs.litellm.ai/docs/proxy/users)

LiteLLM disclosed compromised PyPI versions `1.82.7` and `1.82.8` in March 2026 and published verified version guidance. This is historical supply-chain evidence, not proof that current releases are compromised. Follow current vendor advisories, trusted provenance and lockfile practices before considering a dependency. [Vendor incident report](https://docs.litellm.ai/blog/security-update-march-2026)

## Fair and bounded experiment

- Predeclare one exact model, provider/route, generation settings, capability profile and dataset for both arms; hold everything constant except the domain skill. Check provider model version/returned identifier where available, and report what cannot be pinned. Avoid random model routers and unplanned fallback.
- Budget requests, not only scored tasks: a tool-using task may require several inference calls; rate limits include attempts and quota can run out mid-run. Preflight rate limits, tool calls, structured final output, token reporting and cancellation without mixing preflight data into results.
- A zero inference price can be recorded as zero only when the applicable tariff and actual usage support that conclusion. Keep unknown cost or missing token counts null; do not convert quota or provider pricing assumptions into measured cost.
- Record actual failures, rate-limit interruptions, partial cohorts and model/provider changes. Do not blindly retry calls with uncertain completion. Do not distribute tasks across providers or keys to evade provider restrictions. Explicit human budget approval remains mandatory for live benchmarks, including free-tier or local runs under the current project contract.
- Use synthetic support data only. Obtain confirmation of the account's plan, region, privacy terms, available quota and any billing risk before choosing the provider. No access, purchase or quota bypass is implied by this research.

## Unresolved

Which already-available provider account and model have sufficient genuinely free quota and tool/schema support? Does the operator accept the provider's privacy terms and authorize a capped real run? Could local hardware complete the fixed-sample experiment within the evaluation window? These require account-specific evidence or operator input; none was tested here.


## Provisional recommendation, 2026-11-28

**First preflight: Gemini Developer API `gemini-3.5-flash-lite`**, using the documented OpenAI-compatible base `https://generativelanguage.googleapis.com/v1beta/openai/`. Google lists free input and output pricing for its Standard tier and describes the model as oriented toward high-volume agentic tasks. This is a reasoned candidate, not a performance comparison or a claim that this account has sufficient free quota. [Google pricing](https://ai.google.dev/gemini-api/docs/pricing), [OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai)

Google documents function calling and structured outputs, and preview combined structured outputs with tools on Gemini 3/4; this does not establish the precise same-request behavior for this model via the OpenAI-compatible route. Test the actual multi-turn tool protocol, returned JSON, token metadata, `temperature` support, timeout and model identifier in a capped preflight. Validate final JSON locally even when using a schema. Google free-tier content may be used to improve its products; synthetic support data only. Check account and regional access, specific per-model quota, reset timing and billing tier before use. [Function calling](https://ai.google.dev/gemini-api/docs/function-calling), [structured outputs](https://ai.google.dev/gemini-api/docs/structured-output), [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)

**Alternative: Groq `openai/gpt-oss-20b`**, base `https://api.groq.com/openai/v1/`. Groq lists local function calling and strict JSON schema support for this model, but says structured outputs cannot be combined with tool use in one request. A common tool-calling phase followed by a separate structured final response is a candidate, subject to a real preflight; budget the extra call. Groq's price page lists paid model pricing, so free-tier eligibility and remaining limits must be verified for the user's account before any call. Provider switch after measured runs start requires a separately reported experiment, not a silent fallback. [Groq tools](https://console.groq.com/docs/tool-use/overview), [structured outputs](https://console.groq.com/docs/structured-outputs), [model pricing](https://console.groq.com/docs/models)

**Other paths:** OpenRouter `:free` variants have a published free-account request ceiling that can be exhausted quickly by multi-turn tasks; avoid its random-model router for a controlled experiment. Local Ollama can be useful if this machine has capacity and the specific local model supports tools and schema output. Neither route is verified in this project.

**Why not LiteLLM now?** The existing spec selects an OpenAI-compatible client; both proposed APIs document compatible endpoints. Adding a gateway introduces another dependency, deployment and failure mode without proving sufficient quota or model quality. A gateway may later help with normalized providers or limits, but requires lead approval under the current spec. Disable cross-model fallback in measured runs; log the actual provider and model. LiteLLM's earlier supply-chain incident is documented above.

**Private CLI router over Tailscale:** Its product name, URL, transport, authentication method, upstream model and subscription terms are unknown. Treat it as a third candidate, not an established OpenAI endpoint. Tailscale connectivity on the host alone does not prove access from containers or authenticate the service. When details are supplied, verify routing from the eventual API/worker network namespace, TLS and authentication, model identity, multi-turn tools, schema output and token counts, plus account terms and quotas. Restrict access and disable logging of secrets. Do not assume OAuth subscription access authorizes third-party automated API usage. Do not configure automatic provider/model fallback during a scored run.

## Local configuration and preflight

An ignored root `.env` was created with mode 0600; the operator subsequently reported adding provider-specific settings and credentials. Credentials were accessed only for operator-authorized tests and have not been recorded here. The current scaffold has no implementation that consumes it: filling it in does not start or validate the stack. To use Groq or a private router, replace the three LLM fields with that provider's endpoint, model and key; do not paste credentials into chat. Use a second account only as a separately approved fallback before a benchmark begins.

After the app exists and the operator authorizes a bounded live preflight, verify actual free-tier/account limits, run a tiny separate synthetic task with the selected provider and model, perform tool calls and final-schema validation, record only sanitized status/usage/model metadata, and stop on errors or uncertain billing. Reserve preflight examples apart from held-out results. No provider requests, network tests or paid inference have been performed for this recommendation. The project requires explicit human authorization and call/token ceilings even for free or local live runs.


## Operator provider names

The operator reports `GEMINI_BASE_URL`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `GROQ_API_KEY`, `GROQ_MODEL`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `CPA_BASE_URL`, `CPA_API_KEY` and `CPA_MODEL`; CPA is a private OpenAI-compatible endpoint reachable over Tailscale. Model fields for Groq, OpenRouter and CPA were reported blank. Names were operator-reported and subsequently checked for the authorized tests. The initial generic `LLM_*` fields are not an implemented provider-selection mechanism. Candidate model IDs are `openai/gpt-oss-20b` on Groq and `nvidia/nemotron-3-ultra-550b-a55b:free` on OpenRouter, both untested in these accounts. CPA model must be discovered from its actual advertised models, not guessed. The operator granted an exception for the prior smoke checks; later credential access requires current authorization.


## Operator smoke test, 2026-11-28

With explicit operator permission, one short synthetic chat completion per provider was attempted. Only sanitized status and model metadata were recorded; no output text, credentials or endpoint host was stored. These checks do not exercise tools, structured output, free-tier limits, billing, the application integration or experiment outcomes.

| Provider | Model | Observed |
|---|---|---|
| Gemini direct | `gemini-3.5-flash-lite` | HTTP 200; nonempty output; usage metadata present |
| Groq | `openai/gpt-oss-20b` | HTTP 403; authenticated models listing also 403; cause not established |
| OpenRouter | `google/gemma-4-26b-a4b-it:free` | HTTP 200; nonempty output; usage metadata present |
| CPA private router | `gemini-3.5-flash-lite` | HTTP 200; nonempty output; usage metadata present |

The configured CPA server root returned 404 for `/models`. Appending `/v1` gave HTTP 200 for `/v1/models` and `/v1/chat/completions`; ten models were advertised and the selected model was among them. This verifies access from the host only, not from a container. The router's upstream provider, failover behavior, underlying subscription terms and billing are still unverified. The operator's `.env` was updated with the selected model fields and `/v1` on the CPA base URL. Groq's candidate model is configured but remains unverified until its 403 is resolved. The [OpenRouter model page](https://openrouter.ai/google/gemma-4-26b-a4b-it:free) documents function calling and JSON mode without JSON-schema enforcement; test actual behavior before relying on it.


## Tool, structured-output and container checks, 2026-11-28

The operator authorized these synthetic, bounded live checks. A tool-call test asked the model to invoke `add_numbers` with 7 and 5, returned 12 through the tool-result message, and checked the next response. A separate strict JSON Schema request checked a two-field object locally. One successful example does not establish general schema enforcement or reliability.

| Endpoint and model | Tool round trip | Separate strict JSON Schema request |
|---|---|---|
| Direct Gemini `gemini-3.5-flash-lite` | HTTP 200; correct arguments and follow-up | HTTP 200; returned expected object |
| CPA `gemini-3.5-flash-lite` | HTTP 200; correct arguments and follow-up | HTTP 200; returned expected object |
| OpenRouter `google/gemma-4-26b-a4b-it:free` | HTTP 429, including a later retry | HTTP 429, including a later retry |
| OpenRouter `liquid/lfm-3-1.7b:free` | HTTP 200; correct arguments and follow-up | HTTP 200; returned expected object |

For OpenRouter, a separate minimal chat request returned HTTP 200 between the failed tool/schema requests; a further diagnostic tool request returned HTTP 429 with error markers indicating upstream provider rate limiting. No retry duration was provided. This does not prove whether the model supports or lacks these capabilities. The [model documentation](https://openrouter.ai/google/gemma-4-26b-a4b-it:free) says JSON mode does not enforce JSON Schema. The `OPENROUTER_MODEL` configuration name was absent during these checks; the previously selected model ID was supplied explicitly for testing.

CPA on the running Flagsmith sandbox container's Docker bridge network successfully fetched `/v1/models` (HTTP 200, selected model listed) and made a short `/v1/chat/completions` request (HTTP 200, nonempty response). Credentials were passed through stdin, not command arguments or files. This proves that container and its present network can reach CPA; the future Heimdall worker's Compose configuration is not yet implemented and remains untested.

Groq `/openai/v1/models` returned HTTP 403 for both authenticated and unauthenticated requests, with and without an explicitly empty proxy configuration. Responses contained Cloudflare block/denial markers. This localizes the symptom to a network/front-door access block before we can evaluate API-key validity, but does not prove its precise cause. No proxy was configured in the test process. Check access from the operator's own Groq console/network or contact Groq with sanitized response metadata; avoid claiming an account, regional or key cause without further evidence.

A separate test of OpenRouter model [`liquid/lfm-3-1.7b:free`](https://openrouter.ai/liquid/lfm-3-1.7b:free) passed both the synthetic tool round trip and the separate strict-schema example. This confirms the API path works for that model at the test time, but is not a model-quality evaluation or proof of general schema guarantees. The model page states prompts and outputs may be retained and used for training; use synthetic data only. It was tested explicitly and was not set as the project default.


## Groq resolution and configuration correction, 2026-11-28

The previous Groq 403 diagnosis is superseded. An unauthenticated request using Python `urllib`'s default user agent returned Cloudflare error 1010. Cloudflare [documents error 1010](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/cloudflare-1xxx-errors/error-1010/) as a client-signature block and recommends a descriptive application user agent in the applicable guidance. Using `User-Agent: heimdall-provider-check/0.1`, authenticated `GET /openai/v1/models` returned HTTP 200 and listed `openai/gpt-oss-20b`; a synthetic tool-call round trip and a separate strict JSON Schema request both returned HTTP 200 and their expected results. The evidence ties the previous failure to the client user-agent choice in this environment, not to a bad key. One example per mode does not prove general reliability, free-tier quota, or simultaneous tool and structured-output support. Groq documents that tools and Structured Outputs cannot be combined in a single request.

The previous local configuration edit inadvertently concatenated `GROQ_MODEL` and `OPENROUTER_MODEL` into one assignment, causing the latter to appear absent. The operator authorized correction: the local file now contains distinct `GROQ_MODEL=openai/gpt-oss-20b` and `OPENROUTER_MODEL=liquid/lfm-3-1.7b:free`, previously tested separately. The ignored file retains mode 0600; credentials were not printed. The scaffold still does not load provider settings. Future HTTP clients should send an honest descriptive application user agent or use the chosen supported client, and verify the actual implementation; no product client has been implemented or tested here.
