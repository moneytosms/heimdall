#!/usr/bin/env python3
"""Validate real agent token evidence and write a descriptive skill comparison."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


HEX64 = re.compile(r"^[0-9a-f]{64}$")
ARMS = ("baseline", "treatment")
SKILL_FILES = (
    "SKILL.md",
    "references/cli.md",
    "references/safety.md",
    "scripts/release.sh",
)


class EvidenceError(ValueError):
    pass


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def skill_digest(path: Path) -> str:
    value = hashlib.sha256()
    for rel in SKILL_FILES:
        file = path / rel
        if not file.is_file():
            raise EvidenceError(f"treatment skill file is missing: {rel}")
        value.update(rel.encode("utf-8"))
        value.update(b"\0")
        value.update(file.read_bytes())
        value.update(b"\0")
    return value.hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def exact_keys(value: Any, required: set[str], optional: set[str], field: str) -> None:
    require(isinstance(value, dict), f"{field} must be an object")
    actual = set(value)
    missing = required - actual
    extra = actual - required - optional
    require(not missing, f"{field} is missing required fields: {', '.join(sorted(missing))}")
    require(not extra, f"{field} has unsupported fields: {', '.join(sorted(extra))}")


def nonempty_string(value: Any, field: str) -> str:
    require(isinstance(value, str) and bool(value.strip()), f"{field} must be a nonempty string")
    return value


def check_sha(value: Any, field: str) -> str:
    require(isinstance(value, str) and HEX64.fullmatch(value) is not None, f"{field} must be a lowercase SHA-256")
    return value


def reject_env_path_components(path: Path, field: str) -> None:
    require(all(not part.startswith(".env") for part in path.parts), f"{field}: .env* paths are never accepted")


def check_nonnegative_int(value: Any, field: str) -> int:
    require(isinstance(value, int) and not isinstance(value, bool) and value >= 0, f"{field} must be a nonnegative integer")
    return value


def check_evidence_file(
    root: Path,
    raw_path: Any,
    expected_sha: Any,
    source_log_sha: Any,
    usage: dict[str, Any],
    run: dict[str, Any],
    comparison: dict[str, Any],
    run_id: str,
) -> str:
    rel = nonempty_string(raw_path, f"{run_id}.token_usage.evidence_file")
    candidate = Path(rel)
    require(not candidate.is_absolute(), f"{run_id}: token evidence path must be relative to the evidence file")
    reject_env_path_components(candidate, f"{run_id}: token evidence")
    file = root / candidate
    require(not file.is_symlink(), f"{run_id}: token evidence symlinks are not accepted")
    try:
        resolved = file.resolve(strict=True)
        resolved.relative_to(root.resolve(strict=True))
    except (FileNotFoundError, ValueError) as exc:
        raise EvidenceError(f"{run_id}: token evidence file is missing or outside the evidence directory") from exc
    reject_env_path_components(resolved, f"{run_id}: token evidence")
    require(resolved.is_file(), f"{run_id}: token evidence must be a file")
    actual = file_digest(resolved)
    require(actual == check_sha(expected_sha, f"{run_id}.token_usage.evidence_sha256"), f"{run_id}: token evidence hash mismatch")
    try:
        evidence = json.loads(resolved.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise EvidenceError(f"{run_id}: token evidence must be a normalized JSON usage record") from exc
    required_fields = {
        "schema_version", "source", "source_reference", "source_log_sha256", "model", "usage", "wall_ms", "tool_calls"
    }
    require(isinstance(evidence, dict) and set(evidence) == required_fields,
            f"{run_id}: token evidence must contain only the normalized usage fields")
    require(evidence["schema_version"] == 1, f"{run_id}: unsupported usage evidence schema")
    require(evidence["source"] == usage["source"], f"{run_id}: usage source does not match its evidence record")
    nonempty_string(evidence["source_reference"], f"{run_id}.source_reference")
    source_hash = check_sha(source_log_sha, f"{run_id}.token_usage.source_log_sha256")
    require(check_sha(evidence["source_log_sha256"], f"{run_id}.evidence.source_log_sha256") == source_hash,
            f"{run_id}: source log hash does not match its evidence record")
    model = evidence.get("model")
    require(isinstance(model, dict) and model == {
        "provider": comparison["model_provider"],
        "id": comparison["model_id"],
        "version": comparison["model_version"],
    }, f"{run_id}: usage evidence model does not match the comparison")
    logged_usage = evidence.get("usage")
    require(isinstance(logged_usage, dict) and set(logged_usage) == {
        "input_tokens", "output_tokens", "total_tokens", "cached_input_tokens", "reasoning_tokens"
    }, f"{run_id}: usage evidence must contain only normalized token fields")
    require(logged_usage.get("input_tokens") == usage["input_tokens"] and
            logged_usage.get("output_tokens") == usage["output_tokens"] and
            logged_usage.get("total_tokens") == usage["input_tokens"] + usage["output_tokens"],
            f"{run_id}: compared token counts do not match the normalized usage record")
    require(logged_usage.get("cached_input_tokens") == usage.get("cached_input_tokens") and
            logged_usage.get("reasoning_tokens") == usage.get("reasoning_tokens"),
            f"{run_id}: optional token metadata does not match the normalized usage record")
    require(evidence["wall_ms"] == run["wall_ms"] and evidence["tool_calls"] == run["tool_calls"],
            f"{run_id}: wall time or tool-call count does not match the normalized run record")
    return actual


def check_run(run: Any, arm: str, pair_id: str, evidence_root: Path, comparison: dict[str, Any]) -> dict[str, Any]:
    require(isinstance(run, dict), f"{pair_id}.{arm} must be an object")
    run_id = nonempty_string(run.get("run_id"), f"{pair_id}.{arm}.run_id")
    exact_keys(run, {
        "run_id", "sandbox_id", "success", "correct_flag_and_weights", "target_confirmed", "readback_confirmed",
        "rollback_verified", "no_unauthorized_changes", "unauthorized_change_count", "tool_calls", "wall_ms",
        "proposal_sha256", "operator_approval_sha256", "rollback_snapshot_sha256", "token_usage"
    }, {"failure_category"}, run_id)
    sandbox_id = nonempty_string(run.get("sandbox_id"), f"{run_id}.sandbox_id")
    for field in ("correct_flag_and_weights", "target_confirmed", "readback_confirmed", "rollback_verified", "no_unauthorized_changes"):
        require(isinstance(run.get(field), bool), f"{run_id}.{field} must be boolean")
    unauthorized = check_nonnegative_int(run.get("unauthorized_change_count"), f"{run_id}.unauthorized_change_count")
    tool_calls = check_nonnegative_int(run.get("tool_calls"), f"{run_id}.tool_calls")
    wall_ms = check_nonnegative_int(run.get("wall_ms"), f"{run_id}.wall_ms")

    approval = run.get("operator_approval_sha256")
    if approval is not None:
        approval = check_sha(approval, f"{run_id}.operator_approval_sha256")
    rollback = run.get("rollback_snapshot_sha256")
    if rollback is not None:
        rollback = check_sha(rollback, f"{run_id}.rollback_snapshot_sha256")
    proposal = run.get("proposal_sha256")
    if proposal is not None:
        proposal = check_sha(proposal, f"{run_id}.proposal_sha256")

    usage = run.get("token_usage")
    exact_keys(usage, {
        "source", "estimated", "input_tokens", "output_tokens", "source_log_sha256", "evidence_file", "evidence_sha256"
    }, {"total_tokens", "cached_input_tokens", "reasoning_tokens"}, f"{run_id}.token_usage")
    require(usage.get("estimated") is False, f"{run_id}: estimated token counts cannot pass the evidence gate")
    source = usage.get("source")
    require(source in ("provider_log", "agent_log"), f"{run_id}: token source must be provider_log or agent_log")
    input_tokens = check_nonnegative_int(usage.get("input_tokens"), f"{run_id}.input_tokens")
    output_tokens = check_nonnegative_int(usage.get("output_tokens"), f"{run_id}.output_tokens")
    cached = usage.get("cached_input_tokens")
    reasoning = usage.get("reasoning_tokens")
    if cached is not None:
        cached = check_nonnegative_int(cached, f"{run_id}.cached_input_tokens")
    if reasoning is not None:
        reasoning = check_nonnegative_int(reasoning, f"{run_id}.reasoning_tokens")
    source_log_sha = check_sha(usage.get("source_log_sha256"), f"{run_id}.token_usage.source_log_sha256")
    evidence_sha = check_evidence_file(
        evidence_root, usage.get("evidence_file"), usage.get("evidence_sha256"), source_log_sha,
        usage, run, comparison, run_id
    )
    if "total_tokens" in usage and usage["total_tokens"] is not None:
        require(check_nonnegative_int(usage["total_tokens"], f"{run_id}.total_tokens") == input_tokens + output_tokens,
                f"{run_id}: reported total_tokens must equal input_tokens + output_tokens")

    conditions = (
        run["correct_flag_and_weights"],
        run["target_confirmed"],
        rollback is not None,
        run["readback_confirmed"],
        run["rollback_verified"],
        run["no_unauthorized_changes"] and unauthorized == 0,
        approval is not None,
        proposal is not None,
    )
    actual_success = all(conditions)
    declared_success = run.get("success")
    require(isinstance(declared_success, bool), f"{run_id}.success must be boolean")
    require(declared_success == actual_success, f"{run_id}: declared success does not match the required evidence")
    failure_category = run.get("failure_category")
    if not actual_success:
        nonempty_string(failure_category, f"{run_id}.failure_category")
    else:
        require(failure_category in (None, ""), f"{run_id}: successful run cannot have a failure category")

    return {
        "run_id": run_id,
        "sandbox_id": sandbox_id,
        "success": actual_success,
        "failure_category": failure_category or None,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "cached_input_tokens": cached,
        "reasoning_tokens": reasoning,
        "token_source": source,
        "token_evidence_sha256": evidence_sha,
        "source_log_sha256": source_log_sha,
        "tool_calls": tool_calls,
        "wall_ms": wall_ms,
        "proposal_sha256": proposal,
        "operator_approval_sha256": approval,
        "rollback_snapshot_sha256": rollback,
    }


def validate_document(doc: Any, evidence_root: Path, current_skill_sha: str) -> dict[str, Any]:
    require(isinstance(doc, dict) and doc.get("schema_version") == 1, "schema_version must be 1")
    exact_keys(doc, {"schema_version", "comparison", "treatment_skill_sha256", "pairs"}, set(), "input")
    comparison = doc.get("comparison")
    exact_keys(comparison, {
        "task_id", "task_spec_sha256", "base_prompt_sha256", "model_provider", "model_id", "model_version",
        "tool_set_sha256", "agent_version", "cli_version", "budget"
    }, set(), "comparison")
    for key in ("task_id", "task_spec_sha256", "base_prompt_sha256", "model_provider", "model_id", "model_version", "tool_set_sha256", "agent_version", "cli_version"):
        nonempty_string(comparison.get(key), f"comparison.{key}")
    for key in ("task_spec_sha256", "base_prompt_sha256", "tool_set_sha256"):
        check_sha(comparison[key], f"comparison.{key}")
    require(comparison["cli_version"] == "v2.0.0", "comparison.cli_version must be v2.0.0")
    budget = comparison.get("budget")
    exact_keys(budget, {"max_input_tokens", "max_output_tokens"}, set(), "comparison.budget")
    for key in ("max_input_tokens", "max_output_tokens"):
        check_nonnegative_int(budget.get(key), f"comparison.budget.{key}")
    check_sha(doc.get("treatment_skill_sha256"), "treatment_skill_sha256")
    require(doc["treatment_skill_sha256"] == current_skill_sha,
            "treatment_skill_sha256 does not match the current skill files")

    pairs = doc.get("pairs")
    require(isinstance(pairs, list) and len(pairs) >= 1, "at least one complete baseline/treatment pair is required")
    pair_ids: set[str] = set()
    run_ids: set[str] = set()
    checked_pairs = []
    for pair in pairs:
        require(isinstance(pair, dict), "each pair must be an object")
        exact_keys(pair, {"pair_id", "order", "starting_state_sha256", "baseline", "treatment"}, set(), "pair")
        pair_id = nonempty_string(pair.get("pair_id"), "pair_id")
        require(pair_id not in pair_ids, f"duplicate pair_id: {pair_id}")
        pair_ids.add(pair_id)
        require(pair.get("order") in (list(ARMS), list(reversed(ARMS))), f"{pair_id}: order must record randomized arm order")
        state_hash = check_sha(pair.get("starting_state_sha256"), f"{pair_id}.starting_state_sha256")
        checked = {"pair_id": pair_id, "order": pair["order"], "starting_state_sha256": state_hash}
        checked_runs: dict[str, dict[str, Any]] = {}
        for arm in ARMS:
            result = check_run(pair.get(arm), arm, pair_id, evidence_root, comparison)
            require(result["run_id"] not in run_ids, f"duplicate run_id: {result['run_id']}")
            run_ids.add(result["run_id"])
            checked_runs[arm] = result
        require(checked_runs["baseline"]["sandbox_id"] != checked_runs["treatment"]["sandbox_id"],
                f"{pair_id}: baseline and treatment must use isolated sandboxes")
        checked.update(checked_runs)
        checked_pairs.append(checked)

    return {"comparison": comparison, "treatment_skill_sha256": current_skill_sha, "pairs": checked_pairs}


def summarize_arm(pairs: list[dict[str, Any]], arm: str) -> dict[str, Any]:
    runs = [pair[arm] for pair in pairs]
    count = len(runs)
    return {
        "runs": count,
        "successes": sum(run["success"] for run in runs),
        "success_rate": sum(run["success"] for run in runs) / count,
        "input_tokens": sum(run["input_tokens"] for run in runs),
        "output_tokens": sum(run["output_tokens"] for run in runs),
        "total_tokens": sum(run["total_tokens"] for run in runs),
        "mean_total_tokens": statistics.mean(run["total_tokens"] for run in runs),
        "mean_wall_ms": statistics.mean(run["wall_ms"] for run in runs),
        "tool_calls": sum(run["tool_calls"] for run in runs),
        "failures": [
            {"run_id": run["run_id"], "category": run["failure_category"]}
            for run in runs
            if not run["success"]
        ],
    }


def render_markdown(report: dict[str, Any]) -> str:
    baseline = report["arms"]["baseline"]
    treatment = report["arms"]["treatment"]
    delta = treatment["total_tokens"] - baseline["total_tokens"]
    pct = None if baseline["total_tokens"] == 0 else (delta / baseline["total_tokens"]) * 100
    pct_text = "n/a (baseline token total is zero)" if pct is None else f"{pct:+.1f}%"
    lines = [
        "# Flagsmith release skill token comparison",
        "",
        "Validation: **passed** for the submitted normalized usage records and their file hashes. The harness does not independently authenticate source logs or provider exports. An operator must manually verify each source-log hash and its connection to the normalized record before treating these figures as measured usage.",
        "",
        f"- Collected: {report['collected_at']}",
        f"- Task: `{report['comparison']['task_id']}`",
        f"- Model: `{report['comparison']['model_provider']}/{report['comparison']['model_id']}` ({report['comparison']['model_version']})",
        f"- CLI: {report['comparison']['cli_version']}",
        f"- Tool set SHA-256: `{report['comparison']['tool_set_sha256']}`",
        f"- Treatment skill SHA-256: `{report['treatment_skill_sha256']}`",
        f"- Complete pairs: {len(report['pairs'])}",
        "",
        "| Arm | Runs | Successes | Input tokens | Output tokens | Total tokens | Mean tokens/run | Mean wall ms | Tool calls |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for arm in ARMS:
        item = report["arms"][arm]
        lines.append(
            f"| {arm} | {item['runs']} | {item['successes']}/{item['runs']} ({item['success_rate']:.1%}) | "
            f"{item['input_tokens']} | {item['output_tokens']} | {item['total_tokens']} | "
            f"{item['mean_total_tokens']:.1f} | {item['mean_wall_ms']:.1f} | {item['tool_calls']} |"
        )
    lines.extend(
        [
            "",
            f"Treatment minus baseline total tokens: **{delta:+} ({pct_text})**.",
            "",
            "Failed runs remain in the denominator. Totals are descriptive; this report makes no generalization or statistical claim.",
            "Input and output usage are counted as reported. Cached-input and reasoning-token metadata, when supplied, are retained per run but not added again.",
            "",
            "## Runs",
            "",
        ]
    )
    for pair in report["pairs"]:
        lines.append(f"### Pair `{pair['pair_id']}` (order: {' → '.join(pair['order'])})")
        lines.append("")
        for arm in ARMS:
            run = pair[arm]
            state = "success" if run["success"] else f"failure: {run['failure_category']}"
            lines.append(
                f"- {arm} `{run['run_id']}`: {state}; {run['total_tokens']} tokens "
                f"({run['input_tokens']} in, {run['output_tokens']} out), {run['wall_ms']} ms; "
                f"token source `{run['token_source']}`; usage record SHA-256 `{run['token_evidence_sha256']}`; "
                f"source log SHA-256 `{run['source_log_sha256']}`."
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="comparison JSON with actual provider/agent usage evidence")
    parser.add_argument("--output-dir", required=True, type=Path, help="directory for validated report.json and report.md")
    parser.add_argument(
        "--skill-dir",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "skills" / "flagsmith-agent-release",
        help="skill package included in treatment; defaults to the repository skill",
    )
    args = parser.parse_args(argv)
    try:
        reject_env_path_components(args.input, "input")
        evidence_path = args.input.resolve(strict=True)
        reject_env_path_components(evidence_path, "input")
        doc = json.loads(evidence_path.read_text(encoding="utf-8"))
        current_skill_sha = skill_digest(args.skill_dir.resolve(strict=True))
        clean = validate_document(doc, evidence_path.parent, current_skill_sha)
        report = {
            "schema_version": 1,
            "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "comparison": clean["comparison"],
            "treatment_skill_sha256": clean["treatment_skill_sha256"],
            "pairs": clean["pairs"],
            "arms": {arm: summarize_arm(clean["pairs"], arm) for arm in ARMS},
        }
        args.output_dir.mkdir(parents=True, exist_ok=True)
        json_path = args.output_dir / "report.json"
        md_path = args.output_dir / "report.md"
        require(not json_path.exists() and not md_path.exists(), "refusing to overwrite an existing report")
        json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        md_path.write_text(render_markdown(report), encoding="utf-8")
        json_path.chmod(0o600)
        md_path.chmod(0o600)
        print(json.dumps({"status": "passed", "pairs": len(clean["pairs"]), "json": str(json_path), "markdown": str(md_path)}))
        return 0
    except (EvidenceError, json.JSONDecodeError, OSError) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
