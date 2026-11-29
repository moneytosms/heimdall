# Toggle Wars hackathon research

Research checked 2026-11-28 IST. Primary sources below are organizers' public pages; the authenticated submission experience was not inspected.

## Eligibility, dates and submission

### Takeaway
The official rules allow teams of 1–4 and multiple track entries for one project; the deadline is November 29, 2026 at 20:00 IST, with no late submissions. Each member must register, and submission requires a public repository, setup/Flagsmith README and short working demo.

### Cited findings
- Event is online, free and open to developers globally. Every participant must register with a WeMakeDevs account; each person joins one team, and each team submits one project. Pre-event work is permitted; AI coding assistance is allowed if participants understand and can explain the submitted code. [Official rules](https://www.wemakedevs.org/hackathons/flagsmith/rules)
- Hacking starts November 26 at 08:00 IST and submissions close November 29 at 20:00 IST. The organizer schedule renders the end as 14:30 UTC, consistent with IST. No late submissions. [Rules](https://www.wemakedevs.org/hackathons/flagsmith/rules); [schedule](https://www.wemakedevs.org/hackathons/flagsmith/schedule)
- Flagsmith must be central; multiple tracks may be entered and judged individually. The public repo, README with setup and Flagsmith use, and short demo video of the working project are required. Ownership remains with creators; teams should agree ownership before submission. [Rules](https://www.wemakedevs.org/hackathons/flagsmith/rules)
- The organizer's event listing says Luma registration provides reminders and does not replace WeMakeDevs registration. [Organizer event listing](https://luma.com/toggle-wars)
- The public [submission URL](https://www.wemakedevs.org/hackathons/flagsmith/submit) appeared as a loading shell to the web reader, so form fields and track-selection mechanics could not be independently examined.

### Inferences
- Register every human team member and verify that the submission UI accepts all intended tracks well before deadline; inspect repo and video while logged out to confirm public access.

### Gaps
- Authenticated form requirements, video format or maximum duration, change-after-submit rules, restrictions on winning multiple prizes, and specific entrant age/geographic prize restrictions were not established from the public pages inspected. Ask organizers if material.
- The official rules explicitly say 1–4, whereas an organizer blog says teams of “any size”; rely on the specific rules and clarify if needed. [Rules](https://www.wemakedevs.org/hackathons/flagsmith/rules); [organizer blog](https://www.wemakedevs.org/blogs/how-to-win-toggle-wars)

## Tracks and judges

### Takeaway
A working integrated demonstration should make Flagsmith central, solve a real problem and clearly show the experiment, approval, self-hosted path and complete CLI skill workflow.

### Cited findings
- Track 01, Test Something Real, offers $2,000: a real Flagsmith A/B experiment, hypothesis, variants, real metric events and explainable results. The organizer explicitly permits simulated users and scripted traffic. [Track page and FAQ](https://www.wemakedevs.org/hackathons/flagsmith)
- Track 02, AI Agents and Feature Flags, offers $1,000: agent/tool using Flagsmith CLI, API or MCP, time saved, human approval and clear output. [Scorecard](https://www.wemakedevs.org/hackathons/flagsmith)
- Track 03 offers PS5 + GTA 6: self-hosted Flagsmith plus a useful reusable integration, dashboard, plugin, starter or other developer tool. Merely running Flagsmith is the starting point. [Track page](https://www.wemakedevs.org/hackathons/flagsmith)
- Track 04 offers $500: an Agent Skill completing a whole Flagsmith job with the CLI; judges consider token efficiency, creative CLI use, complete workflow and safety. Organizer says winning skills are merged into its official skills repository. [Track page](https://www.wemakedevs.org/hackathons/flagsmith)
- Cross-track criteria are substantive Flagsmith use, impact, creativity and demo video. The organizer blog recommends a two-to-three-minute demo, illustrating the problem, working product and Flagsmith. The formal rules say “short” but do not specify a maximum. [Scorecard](https://www.wemakedevs.org/hackathons/flagsmith); [organizer guidance](https://www.wemakedevs.org/blogs/how-to-win-toggle-wars)
- The organizer warns about unstable identities, missing exposure on one arm, conversion events without matching identities, starting with non-multivariate flags, repeatedly stopping on favorable readings and overstating wide credible intervals. [Organizer guidance](https://www.wemakedevs.org/blogs/how-to-win-toggle-wars)
- The headline advertises “$5K in prizes” plus a console bundle, while explicitly listed cash awards total $3,500; no breakdown explaining the difference was established. Do not independently claim a $5,000 cash pool. [Event page](https://www.wemakedevs.org/hackathons/flagsmith)

### Inferences
- Simulated identities are allowed by event rules, but Heimdall's stronger requirement for real LLM task execution remains a project choice. Demonstrating actual timing/token evidence and clearly labeling pending or inconclusive results matches the published scorecard.

### Gaps
- No formal numerical weighting of the four criteria was found on the scorecard. The organizer blog describes the demo as a quarter of the scorecard, but this is not a published scoring rubric with exact weights. [Organizer guidance](https://www.wemakedevs.org/blogs/how-to-win-toggle-wars)
