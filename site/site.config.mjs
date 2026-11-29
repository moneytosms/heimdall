// The one file you edit per project. Everything else reads from here.
// Placeholders are filled by the skill's scripts/init.sh from `git remote`.
const owner = "moneytosms";
const repoName = "heimdall";

export default {
  name: "Heimdall",
  tagline: "Experiment. Govern. Release.",
  description: "Self-hostable control plane for AI agent behavioural releases, native Flagsmith experiments, and hash-approved mutations.",
  owner,
  repoName,
  branch: "main",
  repoUrl: `https://github.com/${owner}/${repoName}`,
  // Project Pages live at https://OWNER.github.io/REPO/. For a custom domain
  // set site to https://docs.example.com and base to "".
  site: `https://${owner}.github.io`,
  base: `/${repoName}`,
  // Shown in the footer. State real constraints (synthetic data, alpha, etc.).
  footnote: "Heimdall · Self-hosted Flagsmith 2.295.2 · MIT License · Verified flows recorded 2026-11-29",
  // Markdown rendered in place under /guide (repo-relative globs, "!" excludes).
  // No copies: a doc fixed in the repo is fixed on the site at the next build.
  guide: ["docs/**/*.md", "contracts/**/*.md", "skills/flagsmith-agent-release/SKILL.md", "skills/flagsmith-agent-release/references/*.md", "README.md"],
  guideRoot: "README.md", // becomes /guide/readme; docs/README.md becomes /guide/
};
