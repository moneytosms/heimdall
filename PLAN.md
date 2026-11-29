# Project plan (all tracks)

Hackathon: Toggle Wars (WeMakeDevs x Flagsmith). Submissions close 8 PM IST, Nov 29, 2026. Late entries are not accepted.
Rules that shape the plan:
- Teams of 1 to 4. Each person is on one team, each team submits ONE project (Rule 1).
- One project can enter several tracks and is judged in each (Rule 5).
- Submission needs a public GitHub repo, a README with setup steps and how Flagsmith is used, and a short demo video.
- Flagsmith must be a core part of the project. AI coding tools are allowed, but every member must be able to explain the code.

## 1. One project, four tracks
One repo, one README, one demo video. Each track is a feature of the same project, not a separate folder or project.

Project idea: a security alert triage dashboard whose behaviour is controlled and tested through Flagsmith.

| Track | Prize | How the project covers it |
|---|---|---|
| T1 Test Something Real | $2,000 | The dashboard runs one real A/B test: severity-ranked vs time-ordered alerts, click metric, 50/50 split |
| T2 AI Agents and Feature Flags | $1,000 | An agent that sets up that experiment from a prompt using the Flagsmith CLI or API, with a human approving changes |
| T3 Build on Open Source Flagsmith | PS5 + GTA 6 | Flagsmith self-hosted with Docker Compose, the whole project runs as a reusable starter template |
| T4 Flagsmith Agent Skills | $500 | An Agent Skill that guides a coding agent through the same experiment job using only the CLI, token count recorded |

Scorecard (all tracks): use of Flagsmith, impact, creativity, demo video.

## 2. Priority order
Time is short (about 1.5 days), so build in this order and stop adding scope when time runs out:
1. T1 core (must finish): app, flag, experiment, results, README, video.
2. T2 agent (second): reuses the flag and experiment definitions from T1.
3. T3 self-hosting (third): a docker-compose file and a switch for the app to point at it.
4. T4 skill (last): a SKILL.md written from what T2 already proved works.
A half-done track hurts the project. Enter only the tracks that are working and demoed by the deadline.

## 3. T1: the experiment
- Hypothesis: a severity-ranked alert list makes analysts open an alert more often than a time-ordered list.
- Flag: `alert_order`, multivariate, values `control` (time order, newest first, plain rows) and `ranked` (severity order with colored badges).
- Split: 50/50. Primary metric: an alert click.
- Traffic: simulated visitors with stable identities, seeded and logged.
- Decision rule: ship `ranked` if its click rate is higher and Flagsmith reports a significant difference. Otherwise keep `control` and report the result honestly.
- Decisions already made by the team: security alert UI, Flagsmith Cloud for T1, Flask and plain JS, click metric.

Judges want one experiment done well, a clear hypothesis, versions behind a flag, a metric from real events and results you can explain. Only about 4 days of data exist, so a click is the right metric.

## 4. T2: AI agent
- Input: a plain-English prompt such as "test ranked vs time-ordered alerts, measure clicks".
- Action: creates the flag, variants and experiment through the Flagsmith CLI or API.
- Safety: prints a diff of the planned changes and waits for a human yes before applying anything.
- Judged on: use of the CLI, API or MCP server, real time saved, human approval, clear output.
- Not verified: no MCP server link is listed on the resources page. Check the Flagsmith docs and Discord before relying on one.

## 5. T3: self-hosted Flagsmith
- `docker-compose.yml` that runs Flagsmith with Experimentation included. Doc: https://docs.flagsmith.com/deployment-self-hosting/hosting-guides/docker#experimentation
- The app reads the API URL and environment key from `.env`, so one switch points it at Cloud or at the self-hosted instance.
- Judged on: self-hosting, integrations and plugins, developer tools, easy for others to reuse. Write the README so a stranger can run it in a few commands.
- Open decision for the team: T1 uses Cloud. The final demo for T3 should run against the self-hosted instance. Decide which one the demo video uses.

## 6. T4: Agent Skill
- A skill folder in the Agent Skills format (https://agentskills.io/specification) that takes a coding agent through the whole job: create flag, variants, experiment, check results, ship the winner.
- Uses only the Flagsmith CLI. Docs: https://docs.flagsmith.com/integrating-with-flagsmith/CLI
- Judged on: completing the whole job, token efficiency (record the token count of the demo run), creative CLI use, safety around production changes.
- Winning skills are merged into the official Flagsmith skills repo. Its link is not on the resources page, so find it before submitting.

## 7. Repository layout (flat, at the repo root)
| Path | Purpose | Track |
|---|---|---|
| README.md | Single README: setup, how Flagsmith is used, results | all |
| PLAN.md | This file | all |
| requirements.txt, .gitignore | Python deps, keeps .env out of git | all |
| app.py | Flask routes: GET /, POST /event | T1 |
| alerts.py | Static security alerts with severity and timestamp | T1 |
| templates/, static/ | Page, variants, click tracking, styling | T1 |
| simulate.py | Seeded visitor simulator, writes results/<timestamp>/ | T1 |
| results/ | Timestamped outputs, seed logged in each run | T1 |
| agent/ | Prompt-to-experiment tool | T2 |
| docker-compose.yml | Self-hosted Flagsmith | T3 |
| skills/ | Agent Skill folder | T4 |

## 8. Setup instructions
Local:
1. `python -m venv venv && source venv/bin/activate`
2. `pip install -r requirements.txt`
3. Create `.env` in the repo root (never commit it) with `FLAGSMITH_ENV_KEY` and `SEED=42`.

Flagsmith Cloud (free tier, done by a team member):
1. Sign up at https://app.flagsmith.com. Create an organisation and a project.
2. Open the Development environment. The client-side environment key is shown during onboarding and later under the environment Settings, SDK Keys. Put it in `.env`.
3. Features, Create Feature: name `alert_order`, multivariate, default value `control`, one variation `ranked` at 50% weight, enable the flag.
4. Set up the experiment (split and success metric) following https://docs.flagsmith.com/experimentation. UI button names may differ from this plan, record the real steps in the README.
5. Do not paste the key into chats or commit it.

## 9. Build steps (commit and push after each)
1. Skeleton: README, .gitignore, requirements (done).
2. Flask app, alert data, flag read via the Flagsmith Python SDK.
3. Frontend with both variants and click tracking.
4. Simulator with fixed seed, results folder.
5. Wire Flagsmith Experimentation (flag, split, metric), results in README. First read the Experimentation docs, the metric mechanism is not verified yet:
   - https://docs.flagsmith.com/experimentation
   - https://docs.flagsmith.com/experimentation/set-up-with-a-coding-agent
   - https://docs.flagsmith.com/experimentation/example-paypal-button
   - https://github.com/Flagsmith/experimentation-demo-app
6. T2 agent.
7. T3 docker-compose and the Cloud or self-hosted switch.
8. T4 skill.
9. Demo video, final README pass, public repo check, submit.

## 10. Timeline (IST)
| When | Work |
|---|---|
| Nov 28 evening | Flagsmith account and flag, steps 2 and 3 |
| Nov 28 night | Step 4, read the Experimentation docs |
| Nov 29 morning | Step 5, first full experiment run |
| Nov 29 late morning to early afternoon | Steps 6 and 7, only if T1 is working |
| Nov 29 1 PM | Freeze scope. T4 only if everything else works |
| Nov 29 3 PM | Record the demo video |
| Nov 29 by 6 PM | Submit, leaving a 2 hour buffer before 8 PM |

## 11. Demo video script (2 to 3 minutes, no length limit is stated)
1. Problem (20 s): long alert lists, does ordering change what analysts open?
2. Hypothesis and flag (30 s): `alert_order` in Flagsmith with the 50/50 split.
3. App (40 s): control and ranked side by side.
4. Experiment run (30 s): run `simulate.py`, show the seed.
5. Results (30 s): Flagsmith results, the winner or an honest null result.
6. Ship (20 s): flip the flag for everyone without a redeploy.
7. Extras for the tracks that are working: agent prompt to experiment (T2), self-hosted instance (T3), skill run with token count (T4).

## 12. Submission checklist
- [ ] Every team member registered with a WeMakeDevs account
- [ ] Public GitHub repo (moneytosms/heimdall must be made public)
- [ ] README with setup steps and how Flagsmith is used
- [ ] Demo video of the working project
- [ ] Flagsmith clearly a core part of the project
- [ ] Tracks entered match what is actually working and demoed
- [ ] Submission form location confirmed (not stated on the rules page, check the Overview or Schedule tab or the registration flow)
- [ ] Optional: star Flagsmith on GitHub for the AirPods draw
- [ ] No secrets in the repo (check `git status` and `git log` for `.env`)
- [ ] Everyone can explain the code

## 13. Risks
- Metric events may not reach Flagsmith Experimentation the way assumed. Verify early, before polish.
- The free tier may limit Experimentation. Check in the dashboard.
- Simulated clicks only prove the pipeline. Say so clearly in the README and the video.
- Spreading across four tracks can weaken the core experiment. Follow the priority order in section 2.
- One project per person, so every track must reuse the same codebase and keep it modular.

## 14. Working rules
- Decisions are made by the team, not the assistant. The assistant asks before writing code.
- Commit and push after each working step. No co-author lines.
- Set and log random seeds. Write results to `results/<timestamp>/`.

## 15. Sprint plan for the product

### What is being built
Heimdall: a security alert triage page where the alert order is set by a Flagsmith flag, and Flagsmith Experimentation measures whether ranking alerts by severity gets more alert opens than time order.

### MVP (3 bullets)
1. A Flask page with about 10 mock security alerts. The order for each visitor comes from the Flagsmith flag `alert_order` (`control` or `ranked`).
2. Clicking an alert sends an event that Flagsmith Experimentation counts. A seeded simulator generates visitors and clicks.
3. Flagsmith shows the results, the winner is shipped by flipping the flag, and the README and demo video explain it.

### Later list (only after the MVP works)
- T2 agent, T3 self-hosting, T4 skill (in that order)
- Real alert data, login, charts, a second metric

### Hello-world path (build first, end to end)
Flagsmith flag -> Flask reads it for one visitor -> page shows one variant -> click -> event reaches Flagsmith. If this works, everything else is polish.

### Time-boxed plan (IST, ends 6 PM Nov 29)
| Block | Time | Work | Done when |
|---|---|---|---|
| 0 | 30 min | Flagsmith account, `alert_order` flag, `.env` | SDK returns the flag value |
| 1 | 1.5 h | Flask app, mock alerts, flag read | Two identities get different orders |
| 2 | 1.5 h | Both variants in the page, click tracking | A click posts an event |
| 3 | 1 h | Seeded simulator, `results/<timestamp>/` | A run logs its seed and counts |
| 4 | 2 h | Wire Experimentation: split and click metric (read the docs first, mechanism unverified) | Dashboard shows both variants and clicks |
| 5 | 1 h | README, results, honest conclusion | A stranger can run it |
| 6 | 3 h | T2 agent, only if blocks 0 to 5 are done | Prompt creates the experiment after approval |
| 7 | 2 h | T3 docker-compose and Cloud or self-hosted switch | App runs against self-hosted |
| 8 | 2 h | T4 skill, record token count | Skill completes the job with the CLI |
| 9 | 1 h | Demo video (3 PM), submit by 6 PM | Public repo, video, form submitted |
Freeze scope at 1 PM. Skip any block that is not working by then.

### Demo script (90 seconds)
1. 0:00 Problem: analysts face long alert lists, does ordering change what they open?
2. 0:15 Flag: show `alert_order` and the 50/50 split in Flagsmith.
3. 0:30 App: control and ranked side by side.
4. 0:45 Run: run the simulator, show the seed. Say that visitors are simulated.
5. 1:05 Result: show Flagsmith results and the winner or an honest null result.
6. 1:20 Ship: flip the flag for everyone, no redeploy.

### Pitch outline (5 slides)
1. Problem: alert fatigue, ordering is a guess.
2. Solution: test the ordering with a real experiment instead of guessing.
3. Demo: the 90 second flow above.
4. Tech and impact: Flagsmith flag plus Experimentation, Flask, simulated traffic. Do not claim measured impact beyond the run.
5. Next steps: real alert data, agent-created experiments (T2), self-hosting (T3), reusable skill (T4).

### Rules for the pitch
- Alerts and traffic are mock or simulated, and the pitch says so.
- No accuracy or impact numbers that were not measured in a logged run.

## 16. A2 findings: how Flagsmith Experimentation works (verified from docs, Nov 29)
Sources read: https://docs.flagsmith.com/experimentation and its pages run-an-experiment, create-metrics, create-an-experiment, statistics, set-up-with-a-coding-agent, example-paypal-button.
Not readable: github.com/Flagsmith/experimentation-demo-app returned 404.

### Event path
App -> Flagsmith SDK -> Flagsmith event ingestion -> the environment's connected warehouse -> metric computed -> Bayesian results on the experiment page. No Amplitude or Mixpanel needed.

### Python SDK calls (flagsmith >= 6.3.0, we have 6.7.0)
- Init: `Flagsmith(environment_key=..., enable_events=True)`
- Exposure, where the user actually sees the variant: `fs.get_experiment_flag("alert_order", identifier=vid)`
- Deferred exposure: `fs.get_identity_flags(vid).get_flag("alert_order")`, then `fs.track_exposure_event("alert_order", identifier=vid, value=flag.variant)` at display time
- Conversion: `fs.track_event("alert_click", identifier=vid)` (name is case-sensitive and must match the metric exactly, unmatched events are silently dropped)
- Events are batched every 10 s. Short scripts must flush or use `EventProcessorConfig(max_buffer_items=1)`, or buffered events are lost at exit.
- Flag and events must use the same identity string. Each identity counts once, in the first variant it saw.

### Dashboard setup, in order
1. Connect a warehouse for the Development environment (managed Flagsmith warehouse on Cloud). Events are rejected without one.
2. Variations need a key. Keyless variations record no exposures. Check that `ranked` has a key.
3. Metrics: Create Metric, name `alert_click`, aggregation Occurrence, direction up, event `alert_click`.
4. Experiments: Create Experiment. Setup (name, hypothesis, flag), Rollout (100% rollout, 50/50 split), Measurement (primary metric `alert_click`, increase), Review & Launch. It starts immediately and locks the flag.

### Statistics
- Bayesian. Per variant vs control: lift, 95% credible interval, chance to beat control.
- Winning above 95% chance, losing below 5%, otherwise inconclusive.
- Shows "collecting data" until each arm has at least 50 identities and 5 conversions. Simulator must exceed this.
- Results recomputed periodically. API refresh: `POST api/v1/environments/<env>/experiments/<id>/results/refresh/` (once per 5 min), read with `GET .../experiments/<id>/results/`.
- Event timestamps older than 10 days or over 24 h in the future are rejected.

### Impact on other tracks
- T2 and T4: the docs' agent path uses Flagsmith CLI v2 (`flagsmith feature create`, `flagsmith feature variant add --key`, `flagsmith api <path>`). The MCP server cannot start experiments, so use the CLI.
- T3: self-hosted Experimentation needs your own ClickHouse or Databricks warehouse. Heavier than expected, reassess at the 1 PM freeze.
- Not verified: free-tier limits for Experimentation (beta), REST path for raw event ingestion (only SDKs documented).

## 17. Decisions update (Nov 29): what makes it stand out
Chosen by the team, replaces the single click metric in sections 3 and 15:
- a) Sharper metric. Hypothesis: severity ranking makes analysts open the critical alert more often. Primary metric `critical_open` (Occurrence, up). Guardrail `alert_click` (Occurrence, should not decrease). Story: "Is your SOC dashboard hiding the attack?"
- b) Simulated SOC analyst personas with a position-bias attention model, seeded and logged. The traffic is modelled, not random, and the pitch says it is simulated.
- c) War-room panel: live chance to beat control, lift and credible interval from the Flagsmith results API, plus a "ship winner" button that flips the flag only after a human confirms. Bridges T1 and T2 in the demo.
Tasks: TASKS.md A0, A7 to A9, A12.
