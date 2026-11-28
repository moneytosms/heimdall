# T1 plan and instructions

Hackathon: Toggle Wars (WeMakeDevs x Flagsmith), Track 01 "Test Something Real" ($2,000).
Deadline: 8 PM IST, Nov 29, 2026. Late submissions are not accepted.
Team: 1 to 4 people, every member registers with a WeMakeDevs account. One team, one project, but a project may enter several tracks (Rule 5).

## 1. What the judges want
Scorecard (all tracks): use of Flagsmith, impact, creativity, demo video.
Track 01 specifically: one experiment done well, clear hypothesis, versions behind a flag, a metric from real events, results you can explain. Simulated traffic is allowed. Only about 4 days of data exist, so use an early metric (a click).

## 2. The experiment
- Hypothesis: a severity-ranked alert list makes analysts open an alert more often than a time-ordered list.
- Flag: `alert_order`, multivariate.
  - `control`: alerts in time order, newest first, plain rows.
  - `ranked`: alerts in severity order (critical first) with colored severity badges.
- Split: 50/50.
- Primary metric: an alert click (one event per visitor session at minimum).
- Unit: one simulated visitor with a stable identity string.
- Decision rule: ship `ranked` if its click rate is higher and Flagsmith reports the difference as significant. Otherwise keep `control` and report the result honestly.

## 3. Architecture
- Flask server renders the page. For each visitor identity it reads `alert_order` through the Flagsmith Python SDK and orders the alerts accordingly.
- Plain JS on the page sends a POST /event on alert click.
- The server forwards the event to Flagsmith Experimentation. The exact mechanism is NOT verified yet. Read these before step 5 and write down what they say:
  - https://docs.flagsmith.com/experimentation
  - https://docs.flagsmith.com/experimentation/set-up-with-a-coding-agent
  - https://docs.flagsmith.com/experimentation/example-paypal-button
  - Demo app: https://github.com/Flagsmith/experimentation-demo-app
- `simulate.py` drives N visitors with a fixed seed and different click probabilities per variant, so there is data to show.

Stack choice: Flask and plain JS. It is the fastest route for a 1.5 day window, has the fewest moving parts, and the Flagsmith Python SDK covers server-side flag evaluation.

## 4. Files (all under t1/)
| File | Purpose |
|---|---|
| README.md | Setup, how Flagsmith is used, results, demo script (required by the rules) |
| PLAN.md | This file |
| requirements.txt | flask, flagsmith, requests, python-dotenv |
| .gitignore | Keeps .env and venv out of git |
| app.py | Flask routes: GET /, POST /event |
| alerts.py | Static security alerts with severity and timestamp |
| templates/index.html | Page for both variants |
| static/app.js | Click tracking |
| static/style.css | Styling, severity badges |
| simulate.py | Seeded visitor simulator, writes results/<timestamp>/ |
| results/ | Timestamped outputs (seed logged in each run) |

## 5. Setup instructions
Local:
1. `cd t1 && python -m venv venv && source venv/bin/activate`
2. `pip install -r requirements.txt`
3. Create `t1/.env` (never commit) with `FLAGSMITH_ENV_KEY` and `SEED=42`.

Flagsmith Cloud (done by a team member, free tier):
1. Sign up at https://app.flagsmith.com. Create an organisation and a project.
2. Open the Development environment. The client-side environment key is shown during onboarding and later under the environment Settings, SDK Keys. Put it in `.env`.
3. Features, Create Feature: name `alert_order`, multivariate, default value `control`, one variation `ranked` at 50% weight, enable the flag.
4. Set up the experiment (split and success metric) following the Experimentation docs above. Button names in the UI may differ from this plan, record the real steps in the README.
5. Do not paste the key into chats or commit it.

## 6. Build steps (commit and push after each)
1. Skeleton: README stub, .gitignore, requirements (done).
2. Flask app, alert data, flag read via the SDK.
3. Frontend with both variants and click tracking.
4. Simulator with fixed seed, results folder.
5. Wire Flagsmith Experimentation (flag, split, metric), finish README with results.
6. Record the demo video, final README pass, confirm the repo is public, submit.

## 7. Timeline (IST)
| When | Work |
|---|---|
| Nov 28 evening | Flagsmith account and flag, steps 2 and 3 |
| Nov 28 night | Step 4, read Experimentation docs |
| Nov 29 morning | Step 5, first full run of the experiment |
| Nov 29 early afternoon | Results, README, fix bugs |
| Nov 29 3 PM | Record demo video |
| Nov 29 by 6 PM | Submit, leaving a 2 hour buffer before 8 PM |

## 8. Demo video script (aim for 2 to 3 minutes, no length limit is stated)
1. Problem (20 s): analysts face long alert lists, does ordering change what they open?
2. Hypothesis and flag (30 s): show `alert_order` in Flagsmith with the 50/50 split.
3. App (40 s): show control and ranked side by side.
4. Experiment run (30 s): run `simulate.py`, show the seed.
5. Results (30 s): show Flagsmith results, state the winner or the null result.
6. Ship (20 s): flip the flag to the winner for everyone, no redeploy.

## 9. Submission checklist
- [ ] Every team member registered with a WeMakeDevs account
- [ ] Public GitHub repo (moneytosms/heimdall must be public)
- [ ] README with setup steps and how Flagsmith is used
- [ ] Demo video of the working project
- [ ] Flagsmith is clearly a core part of the project
- [ ] Submission form location confirmed (not stated on the rules page, check the Overview or Schedule tab or the registration flow)
- [ ] Optional: star Flagsmith on GitHub for the AirPods draw
- [ ] No secrets in the repo (check `git log` and `git status` for `.env`)
- [ ] Everyone can explain the code (AI tools are allowed, but you must be able to explain what you built)

## 10. Risks
- Metric events may not reach Flagsmith Experimentation the way assumed. Verify early, before building polish.
- The free tier may limit Experimentation. Check in the dashboard before relying on it.
- Simulated clicks only prove the pipeline, so state clearly in the README and video that traffic is simulated.
- Only one project per person. T2 to T4 must reuse this same project, so keep code modular.

## 11. Working rules for this team
- Decisions are made by the team, not the assistant. The assistant asks before writing code.
- Commit and push after each working step. No co-author lines.
- Set and log random seeds. Write results to `results/<timestamp>/`.
