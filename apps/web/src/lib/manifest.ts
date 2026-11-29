import { isRecord } from "@/lib/api";

const manifestKeys = [
  "schema_version",
  "agent_slug",
  "model",
  "system_prompt",
  "skills",
  "tools",
  "harness",
];
const modelKeys = ["profile", "name", "temperature", "max_output_tokens"];
const harnessKeys = ["max_steps", "timeout_seconds", "max_total_tokens"];

function hasExactKeys(value: Record<string, unknown>, keys: string[]) {
  return (
    Object.keys(value).length === keys.length &&
    keys.every((key) => Object.hasOwn(value, key))
  );
}

function isPositiveInteger(value: unknown) {
  return typeof value === "number" && Number.isInteger(value) && value > 0;
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

export function parseReleaseManifest(
  text: string,
  expectedAgentSlug: string,
): { manifest: Record<string, unknown> | null; error: string | null } {
  let value: unknown;
  try {
    value = JSON.parse(text) as unknown;
  } catch {
    return { manifest: null, error: "Enter valid JSON." };
  }

  if (!isRecord(value) || !hasExactKeys(value, manifestKeys))
    return {
      manifest: null,
      error: "Manifest must use the exact release schema fields.",
    };
  if (value.schema_version !== 1)
    return { manifest: null, error: "schema_version must be 1." };
  if (
    typeof value.agent_slug !== "string" ||
    !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(value.agent_slug) ||
    value.agent_slug !== expectedAgentSlug
  )
    return {
      manifest: null,
      error: `agent_slug must match the registered agent (${expectedAgentSlug}).`,
    };
  if (!isRecord(value.model) || !hasExactKeys(value.model, modelKeys))
    return {
      manifest: null,
      error:
        "model must contain only profile, name, temperature, and max_output_tokens.",
    };
  if (
    !isNonEmptyString(value.model.profile) ||
    !isNonEmptyString(value.model.name)
  )
    return {
      manifest: null,
      error: "model.profile and model.name are required.",
    };
  if (
    typeof value.model.temperature !== "number" ||
    !Number.isFinite(value.model.temperature) ||
    value.model.temperature < 0 ||
    value.model.temperature > 2
  )
    return {
      manifest: null,
      error: "model.temperature must be a finite number from 0 to 2.",
    };
  if (!isPositiveInteger(value.model.max_output_tokens))
    return {
      manifest: null,
      error: "model.max_output_tokens must be a positive integer.",
    };
  if (
    !isNonEmptyString(value.system_prompt) ||
    value.system_prompt.length > 100_000
  )
    return {
      manifest: null,
      error: "system_prompt must contain between 1 and 100,000 characters.",
    };
  if (!Array.isArray(value.skills))
    return { manifest: null, error: "skills must be an array." };

  const skillNames = new Set<string>();
  for (const skill of value.skills) {
    if (
      !isRecord(skill) ||
      !hasExactKeys(skill, ["name", "content"]) ||
      !isNonEmptyString(skill.name) ||
      !isNonEmptyString(skill.content) ||
      skill.content.length > 100_000
    )
      return {
        manifest: null,
        error:
          "Each skill must contain only a name and non-empty content under 100,000 characters.",
      };
    if (skillNames.has(skill.name))
      return { manifest: null, error: "Skill names must be unique." };
    skillNames.add(skill.name);
  }

  if (
    !Array.isArray(value.tools) ||
    value.tools.some((tool) => !isNonEmptyString(tool))
  )
    return {
      manifest: null,
      error: "tools must be an array of non-empty capability names.",
    };
  if (new Set(value.tools).size !== value.tools.length)
    return { manifest: null, error: "Tool names must be unique." };
  if (!isRecord(value.harness) || !hasExactKeys(value.harness, harnessKeys))
    return {
      manifest: null,
      error:
        "harness must contain only max_steps, timeout_seconds, and max_total_tokens.",
    };
  if (
    !isPositiveInteger(value.harness.max_steps) ||
    !isPositiveInteger(value.harness.timeout_seconds) ||
    !isPositiveInteger(value.harness.max_total_tokens)
  )
    return {
      manifest: null,
      error: "Each harness limit must be a positive integer.",
    };

  return { manifest: value, error: null };
}
