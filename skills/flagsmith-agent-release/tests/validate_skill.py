from __future__ import annotations

import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "SKILL.md"


def main() -> int:
    text = SKILL.read_text(encoding="utf-8")
    lines = text.splitlines()
    if len(lines) >= 150:
        raise SystemExit("SKILL.md must stay under 150 lines")
    if not lines or lines[0] != "---":
        raise SystemExit("SKILL.md must begin with YAML frontmatter")
    try:
        end = lines.index("---", 1)
    except ValueError as exc:
        raise SystemExit("SKILL.md frontmatter is not closed") from exc
    fields = {}
    for line in lines[1:end]:
        match = re.fullmatch(r"([a-z][a-z0-9_-]*):\s*(.+)", line)
        if not match:
            raise SystemExit(f"invalid frontmatter line: {line}")
        fields[match.group(1)] = match.group(2).strip().strip('"\'')
    expected = {"name", "description", "license", "compatibility"}
    missing = expected - fields.keys()
    if missing:
        raise SystemExit(f"missing frontmatter fields: {', '.join(sorted(missing))}")
    if fields["name"] != ROOT.name:
        raise SystemExit("skill name must match its directory")
    if len(fields["name"]) > 64 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", fields["name"]):
        raise SystemExit("skill name must be lowercase kebab-case and at most 64 characters")
    if not fields["description"] or len(fields["description"]) > 1024:
        raise SystemExit("description must contain 1 to 1024 characters")
    if not fields["license"] or not fields["compatibility"] or len(fields["compatibility"]) > 500:
        raise SystemExit("license must be nonempty and compatibility must be at most 500 characters")
    for rel in ("references/cli.md", "references/safety.md", "scripts/release.sh", "tests/test_release.sh"):
        if not (ROOT / rel).is_file():
            raise SystemExit(f"required skill file is missing: {rel}")
    print("skill metadata: passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
