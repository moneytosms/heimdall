#!/usr/bin/env python3
"""Dependency-free scaffold integrity checks, not application tests."""
import json
from pathlib import Path

root = Path(__file__).resolve().parent.parent
files = list((root / "contracts").rglob("*.json"))
assert files, "missing contract files"
for file in files:
    json.loads(file.read_text())
schema = json.loads((root / "contracts/release-manifest.schema.json").read_text())
assert schema["additionalProperties"] is False
control = json.loads((root / "contracts/fixtures/release-control.json").read_text())
treatment = json.loads((root / "contracts/fixtures/release-treatment.json").read_text())
assert not control["skills"] and treatment["skills"]
assert {**control, "skills": treatment["skills"]} == treatment
assert set(control) == set(schema["required"])
for name in ("infra", "backend", "frontend", "sdk", "experimentation", "skill"):
    assert (root / f"docs/briefs/{name}.md").is_file(), name
print(f"Scaffold checks passed: {len(files)} JSON files and six briefs")
