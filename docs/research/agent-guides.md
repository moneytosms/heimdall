# Agent instructions and workflow research

Research date: 2026-11-28. Scope: public guidance, its limits, and a focused audit of Heimdall's current guides. The repository observations below were inspected locally and are not claims of runtime testing.

## What does the Karpathy-branded guidance actually say?

### Takeaway

The popular four-rule file is community-written guidance derived from Karpathy's observations, not evidence that Karpathy personally authored or endorses this exact file. Its four principles align with explicit thinking, simplicity, surgical changes and verifiable outcomes; they are useful heuristics, not evidence of measured benefit on Heimdall.

### Cited findings

- The `andrej-karpathy-skills` repository describes its `CLAUDE.md` as derived from his observations on LLM coding pitfalls. It is hosted under the community project account, not presented as his official repository. [Project repository](https://github.com/multica-ai/andrej-karpathy-skills), [guideline skill](https://github.com/multica-ai/andrej-karpathy-skills/blob/main/skills/karpathy-guidelines/SKILL.md)
- The community adaptation names four principles: think before coding; simplicity first; surgical changes; and goal-driven execution. [Community guide](https://www.claudemap.org/en/explore/andrej-karpathy-skills)
- A Karpathy interview discusses agent-assisted research and implementation and human bottlenecks, but does not establish his authorship of that four-rule file. [Interview transcript](https://content.delphi.co/karpathy/skill-issue-andrej-karpathy-on-code-b2a262651c1f)

### Inferences

- Use the four principles where relevant, without representing the community file as an official Karpathy standard or assuming a generic prompt replaces project-specific checks.
- Heimdall's user-supplied global instructions already express the four principles; the tracked project-root `AGENTS.md` does not itself contain that global text. Availability to other environments depends on their actual instructions, so do not assume every external worker inherits this conversation's global rules.

### Gaps

- No direct primary source was found establishing Karpathy authored or endorsed the complete four-rule document. No experiment has assessed those rules in this repository.

## How should Codex and Claude load layered guides?

### Takeaway

A layered monorepo structure is supported, but Codex and Claude Code have different loading semantics. The original root `CLAUDE.md` was a prose link, which was not a reliable automatic import under Claude's documented default; it has since been changed to `@AGENTS.md`.

### Cited findings

- Codex reads applicable instruction files through the directory hierarchy, with closer instructions taking precedence. Its combined project instruction content has a default 32 KiB limit; inspect actual loading rather than assuming every guide is active. [OpenAI AGENTS.md guide](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
- Claude Code v2.1.277+ reads `AGENTS.md` directly only if no project `CLAUDE.md` or `CLAUDE.local.md` exists in the working-directory ancestry by default. A prose instruction to read `AGENTS.md` loads it only if Claude chooses; Anthropic recommends `@AGENTS.md` import, or enabling both instruction types. When enabled for both, duplicate imported instructions are skipped. [Anthropic memory documentation](https://code.claude.com/docs/en/memory#when-claude-code-reads-agents-md)
- Nested Claude `AGENTS.md` discovery with the both-enabled setting is documented as on demand when a file is opened via the Read tool. Nested loading depends on session settings and version; a root `@AGENTS.md` import alone does not establish that nested instructions auto-load. [Anthropic memory documentation](https://code.claude.com/docs/en/memory#when-claude-code-reads-agents-md)
- Anthropic advises short, actionable instruction files, checks agents can run, and path-scoped rules when relevant. It distinguishes instructions from deterministic enforcement. [Claude Code best practices](https://code.claude.com/docs/en/best-practices)
- The AGENTS.md project recommends concrete setup, build, test and convention instructions relevant to the repository. [AGENTS.md](https://agents.md/)

### Inferences

- Replace the root `CLAUDE.md` prose-only pointer with documented `@AGENTS.md` import, then verify actual Claude and Codex loading with their respective inspection tools. Also explicitly solve nested-guide loading for Claude: use the documented both-files setting where supported, or small nested `CLAUDE.md` imports for areas that need compatibility; test the chosen configuration rather than assume Markdown links trigger loading.
- Root `AGENTS.md` links directory-level guides, and those link specific owners, briefs and references. This is a useful human navigational hierarchy; its existence alone is not proof all supported agents load it correctly.
- Most project targets in `Makefile` currently fail deliberately. The guides should prominently point to `make help`/`make scaffold-check`, describe placeholders as unimplemented, and avoid implying that tests exist or must pass before implementation. Add exact single-test commands only once real runners are installed.
- Avoid contradictory instruction precedence: Heimdall says local guides cannot weaken root invariants, while native Codex says deeper instructions take precedence in a conflict. Make guides consistent and test effective discovery; repository prose is not a security boundary.
- Preserve and update current handoff state, but avoid uncontrolled duplication across guides, living docs and spec. In parallel work, shared docs are lead-owned and workers report changes in handoffs.

### Gaps

- Runtime loading in the user's actual Claude Code and Codex versions has not been tested; no assumption of automatic loading should be presented as observed fact.
- Markdown links and `@` imports are distinct mechanisms. The root import has been corrected, but actual loading and nested guide discovery have not been tested in a Claude Code session.

## What evidence exists that instruction files improve outcomes?

### Takeaway

Empirical findings are mixed and depend on repositories, instructions and measurement. Treat guide maintenance as an experiment, not a guaranteed productivity multiplier.

### Cited findings

- A September 2026 revision of an evaluation across SWE-bench and developer-authored files found context files did not generally improve task success and raised average inference cost by over 20% in the settings evaluated; it found nonstandard requirements more useful than generic repository overviews. This is a preprint and is not a Heimdall benchmark. [Gloaguen et al., arXiv:2602.11988](https://arxiv.org/abs/2602.11988)
- A separate study of 10 repositories and 124 pull requests reported lower median runtime and output-token consumption with AGENTS.md, with comparable task completion; this is a different sample and outcome, so it does not establish the same result for Heimdall. [Lulla et al., arXiv:2601.20404](https://arxiv.org/abs/2601.20404)

### Inferences

- Prefer concise, scoped, concrete instructions and periodically evaluate task success, violations and total token use against a baseline. Do not promise performance gains without matched task measurements.

### Gaps

- Neither study proves that this repository's current hierarchy improves correctness, cost or safety. No paired evaluation has been run here.
