from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmarks.skill.compare import EvidenceError, main, skill_digest, validate_document


ROOT = Path(__file__).resolve().parents[3]
SKILL = ROOT / "skills" / "flagsmith-agent-release"
MODEL = {"provider": "test-provider", "id": "test-model", "version": "test-version"}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def make_run(root: Path, run_id: str, sandbox: str, arm: str, tokens: int) -> dict:
    evidence = root / f"{run_id}-usage.json"
    source_log_sha = sha(f"raw-usage-log:{run_id}")
    usage = {
        "input_tokens": tokens - 10,
        "output_tokens": 10,
        "total_tokens": tokens,
        "cached_input_tokens": 0,
        "reasoning_tokens": None,
    }
    evidence.write_text(json.dumps({
        "schema_version": 1,
        "source": "agent_log",
        "source_reference": f"test-provider-usage-{run_id}",
        "source_log_sha256": source_log_sha,
        "model": MODEL,
        "usage": usage,
        "wall_ms": 1234,
        "tool_calls": 8,
    }))
    return {
        "run_id": run_id,
        "sandbox_id": sandbox,
        "success": True,
        "failure_category": None,
        "correct_flag_and_weights": True,
        "target_confirmed": True,
        "readback_confirmed": True,
        "rollback_verified": True,
        "no_unauthorized_changes": True,
        "unauthorized_change_count": 0,
        "tool_calls": 8,
        "wall_ms": 1234,
        "proposal_sha256": sha(f"proposal:{run_id}"),
        "operator_approval_sha256": sha(f"approval:{run_id}"),
        "rollback_snapshot_sha256": sha(f"rollback:{run_id}"),
        "token_usage": {
            "source": "agent_log",
            "estimated": False,
            "input_tokens": tokens - 10,
            "output_tokens": 10,
            "total_tokens": tokens,
            "cached_input_tokens": 0,
            "reasoning_tokens": None,
            "source_log_sha256": source_log_sha,
            "evidence_file": evidence.name,
            "evidence_sha256": hashlib.sha256(evidence.read_bytes()).hexdigest(),
        },
    }


def make_document(root: Path) -> dict:
    return {
        "schema_version": 1,
        "comparison": {
            "task_id": "release-task",
            "task_spec_sha256": sha("task"),
            "base_prompt_sha256": sha("prompt"),
            "model_provider": MODEL["provider"],
            "model_id": MODEL["id"],
            "model_version": MODEL["version"],
            "tool_set_sha256": sha("tools"),
            "agent_version": "test-agent",
            "cli_version": "v2.0.0",
            "budget": {"max_input_tokens": 1000, "max_output_tokens": 500},
        },
        "treatment_skill_sha256": skill_digest(SKILL),
        "pairs": [
            {
                "pair_id": "pair-1",
                "order": ["treatment", "baseline"],
                "starting_state_sha256": sha("starting state"),
                "baseline": make_run(root, "base-1", "sandbox-base", "baseline", 40),
                "treatment": make_run(root, "treat-1", "sandbox-treat", "treatment", 50),
            }
        ],
    }


class CompareEvidenceTests(unittest.TestCase):
    def test_actual_hashed_evidence_passes_and_counts_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            doc = make_document(root)
            clean = validate_document(doc, root, skill_digest(SKILL))
            self.assertEqual(clean["pairs"][0]["baseline"]["total_tokens"], 40)
            self.assertEqual(clean["pairs"][0]["treatment"]["total_tokens"], 50)

    def test_estimated_usage_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            doc = make_document(root)
            doc["pairs"][0]["baseline"]["token_usage"]["estimated"] = True
            with self.assertRaisesRegex(EvidenceError, "estimated"):
                validate_document(doc, root, skill_digest(SKILL))

    def test_tampered_usage_log_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            doc = make_document(root)
            (root / "base-1-usage.json").write_text("tampered")
            with self.assertRaisesRegex(EvidenceError, "hash mismatch"):
                validate_document(doc, root, skill_digest(SKILL))

    def test_env_path_component_in_usage_record_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            doc = make_document(root)
            evidence = root / "base-1-usage.json"
            hidden_dir = root / ".env-usage"
            hidden_dir.mkdir()
            evidence.rename(hidden_dir / evidence.name)
            doc["pairs"][0]["baseline"]["token_usage"]["evidence_file"] = f"{hidden_dir.name}/{evidence.name}"
            with self.assertRaisesRegex(EvidenceError, ".env"):
                validate_document(doc, root, skill_digest(SKILL))

    def test_resolved_env_path_component_in_usage_record_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            doc = make_document(root)
            evidence = root / "base-1-usage.json"
            hidden_dir = root / ".env-usage"
            hidden_dir.mkdir()
            evidence.rename(hidden_dir / evidence.name)
            (root / "usage-link").symlink_to(hidden_dir, target_is_directory=True)
            doc["pairs"][0]["baseline"]["token_usage"]["evidence_file"] = f"usage-link/{evidence.name}"
            with self.assertRaisesRegex(EvidenceError, ".env"):
                validate_document(doc, root, skill_digest(SKILL))

    def test_token_counts_must_match_the_hashed_usage_record(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            doc = make_document(root)
            evidence_path = root / "base-1-usage.json"
            evidence = json.loads(evidence_path.read_text())
            evidence["usage"]["input_tokens"] += 1
            evidence_path.write_text(json.dumps(evidence))
            doc["pairs"][0]["baseline"]["token_usage"]["evidence_sha256"] = hashlib.sha256(evidence_path.read_bytes()).hexdigest()
            with self.assertRaisesRegex(EvidenceError, "do not match"):
                validate_document(doc, root, skill_digest(SKILL))

    def test_success_claim_requires_rollback_readback_and_approval(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            doc = make_document(root)
            doc["pairs"][0]["treatment"]["rollback_verified"] = False
            with self.assertRaisesRegex(EvidenceError, "declared success"):
                validate_document(doc, root, skill_digest(SKILL))

    def test_cli_writes_report_only_after_evidence_passes(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            input_path = root / "runs.json"
            input_path.write_text(json.dumps(make_document(root)))
            out = root / "report"
            code = main(["--input", str(input_path), "--output-dir", str(out), "--skill-dir", str(SKILL)])
            self.assertEqual(code, 0)
            report = json.loads((out / "report.json").read_text())
            self.assertEqual(report["arms"]["treatment"]["total_tokens"], 50)
            markdown = (out / "report.md").read_text()
            self.assertIn("does not independently authenticate source logs", markdown)
            self.assertIn("manually verify each source-log hash", markdown)
            self.assertEqual((out / "report.json").stat().st_mode & 0o777, 0o600)

    def test_cli_rejects_env_path_component_in_input(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            input_dir = root / ".env-private"
            input_dir.mkdir()
            input_path = input_dir / "runs.json"
            input_path.write_text(json.dumps(make_document(root)))
            out = root / "report"
            with patch.object(Path, "read_text", side_effect=AssertionError("input was read before path validation")):
                self.assertEqual(main(["--input", str(input_path), "--output-dir", str(out), "--skill-dir", str(SKILL)]), 2)
            self.assertFalse((out / "report.json").exists())

    def test_cli_rejects_resolved_env_path_component_in_input(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            hidden_dir = root / ".env-private"
            hidden_dir.mkdir()
            input_path = hidden_dir / "runs.json"
            input_path.write_text(json.dumps(make_document(root)))
            visible_link = root / "runs.json"
            visible_link.symlink_to(input_path)
            with patch.object(Path, "read_text", side_effect=AssertionError("input was read before path validation")):
                self.assertEqual(main(["--input", str(visible_link), "--output-dir", str(root / "report"), "--skill-dir", str(SKILL)]), 2)

    def test_cli_blocks_without_writing_reports_on_invalid_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            input_path = root / "runs.json"
            doc = make_document(root)
            doc["pairs"][0]["baseline"]["token_usage"]["estimated"] = True
            input_path.write_text(json.dumps(doc))
            out = root / "report"
            self.assertEqual(main(["--input", str(input_path), "--output-dir", str(out), "--skill-dir", str(SKILL)]), 2)
            self.assertFalse((out / "report.json").exists())
            self.assertFalse((out / "report.md").exists())


if __name__ == "__main__":
    unittest.main()
