# TASKS

Read this first. One task list for the whole team and their AI assistants.
Details and reasoning: [PLAN.md](PLAN.md). Deadline: submit by 6 PM IST Nov 29 (hard close 8 PM).

## Rules for anyone (human or AI) picking up a task
1. Pull first: `git pull --ff-only`.
2. Claim a task: put your name in `Owner` and set `Status` to `doing`, commit and push that change before coding.
3. Nidhi has delegated product decisions to her assistant (Nov 29). Decisions are recorded under Fixed decisions. Do not reopen them without asking Nidhi.
4. Small commits, push after each working step. No co-author lines.
5. Never commit `.env`, `.env.*`, keys or editor swap files. Check `git status` before every commit.
6. Do not change existing logic in someone else's task without asking.
7. Mark `done` only after running it. Write what you ran in `Proof`.
8. Python: plain scripts, small functions, Flask + plain JS. Seeds set and logged, outputs in `results/<timestamp>/`.

Status values: `todo`, `doing`, `blocked`, `done`, `cut`.

## Fixed decisions (do not reopen)
- Product: security alert triage page, Heimdall.
- Experiment: flag `alert_order`, values `control` (time order) and `ranked` (severity order + badges), 50/50.
- Metrics: primary `critical_open` (visitor opens a critical-severity alert, direction up), guardrail `alert_click` (any alert opened, should not decrease). Event names must match the Flagsmith metrics exactly.
- Traffic: simulated SOC analyst personas with a position-bias attention model (people open what is near the top, plus some skill at spotting critical alerts). Pitch says it is simulated.
- War-room panel in the app: live chance-to-beat-control from the Flagsmith results API, and a "ship winner" button that flips the flag only after a human confirms.
- How Flagsmith Experimentation works: PLAN.md section 16.
- Stack: Flask + plain JS, Flagsmith Python SDK, Flagsmith Cloud for T1.
- Layout: flat repo root, one project entered in several tracks.

- D1: Demo runs on Flagsmith Cloud. Self-hosted Experimentation needs our own ClickHouse or Databricks, too heavy for today.
- D2: Rotate the Flagsmith client key before the repo goes public (Nidhi, in the dashboard).
- D3: Target tracks T1 and T2 (war-room panel + agent). T4 if time. T3 cut unless everything else is done by 1 PM.
- Alerts: 12 realistic SOC alerts (title, severity, host, user, MITRE technique, source, timestamp). 2 critical alerts that are part of one attack chain, buried at positions 8 and 11 in time order.
- Simulation: cascade click model (Craswell et al., WSDM 2008): analysts scan top-down, open the first alert that catches them, then stop. Three personas with different attention decay and skill. Traffic goes through the real app API, not straight to Flagsmith.
- Admin API key for the war-room panel lives in `.env` as `FLAGSMITH_ADMIN_KEY`, server-side only, never sent to the browser.
- Versions pinned in requirements.txt.

## T1 MVP (must ship)
| ID | Task | Depends | Files | Done when | Owner | Status | Proof |
|---|---|---|---|---|---|---|---|
| A1 | Flagsmith Cloud: project, `alert_order` multivariate flag, `.env` in repo root | none | `.env` (local only) | SDK call returns `control` or `ranked` | Nidhi | done | Python SDK `get_identity_flags` for identities v0 to v9 returned 5 `ranked`, 5 `control` (Nov 29) |
| A2 | Read Experimentation docs, write in PLAN.md how click events reach Flagsmith | none | PLAN.md | Mechanism written with doc links | Nidhi (assistant) | done | PLAN.md section 16, from Flagsmith docs |
| A0 | Dashboard: connect managed warehouse to Development env, give `ranked` variation a key, create metrics `critical_open` and `alert_click` (Occurrence). Do NOT create the experiment yet | A1 | none | Metrics listed in dashboard | Nidhi | todo | |
| A3 | Alert data shape | none | none | Decided, see Fixed decisions | Nidhi (assistant) | done | Fixed decisions |
| A4 | `alerts.py`: mock alerts with severity and timestamp | A3 | alerts.py | Imports and lists alerts | Nidhi (assistant) | done | `ordered()` puts a08, a11 at positions 8, 11 in control and first in ranked |
| A5 | `app.py`: GET / reads flag per visitor identity, orders alerts | A1, A4 | app.py | Two identities get different orders | Nidhi (assistant) | done | Flask test client: /api/alerts sets vid cookie; v0..v9 got 5 ranked, 5 control |
| A6 | Page: both variants, severity badges for `ranked` | A5 | templates/, static/ | Both variants render | Nidhi (assistant) | done | Browser check of /?preview=ranked: badges, critical rows first |
| A7 | Click tracking: JS posts to POST /event with alert id and severity | A6 | static/app.js, app.py | Click logged on server | Nidhi (assistant) | done | curl POST /api/event with vid cookie returned 200 ok; preview mode sends no events |
| A8 | Exposure via `get_experiment_flag`, events via `track_event("alert_click")` and `track_event("critical_open")` | A0, A2, A7 | app.py | Dashboard receives events per variant | | todo | |
| A9 | `simulate.py`: seeded analyst personas, flushes events | A8 | simulate.py, results/ | Run logs seed, each arm gets 50+ identities and 5+ conversions | Nidhi (assistant) | done | Local run seed=42 n=300 (scratch, not committed): control 153 / 22 critical opens, ranked 147 / 125. Live run waits for A0 |
| A10 | Full run, read results in Flagsmith, ship winner by flipping flag | A8, A9 | none | Winner (or null result) recorded | | todo | |
| A12 | War-room panel: results API (chance to beat control, lift, interval) and "ship winner" button with human confirm | A10 | app.py, templates/, static/ | Panel shows live results, flag flips only after confirm | | todo | |
| A11 | README: setup, run, how Flagsmith is used, results, simulated-traffic note | A10 | README.md | A stranger can run it | | todo | |

## Extra tracks (start only when A1 to A8 work, freeze at 1 PM)
| ID | Track | Task | Depends | Files | Done when | Owner | Status | Proof |
|---|---|---|---|---|---|---|---|---|
| B1 | T2 | Agent (Flagsmith CLI v2) turns a prompt into flag + experiment, shows diff, waits for yes | A1 | agent/ | Creates experiment only after approval | | todo | |
| C1 | T3 | `docker-compose.yml` for self-hosted Flagsmith with Experimentation | none | docker-compose.yml | Dashboard runs locally | | todo | |
| C2 | T3 | App switches between Cloud and self-hosted via `.env` | C1, A5 | app.py | App works against self-hosted | | todo | |
| D4 | T4 | Agent Skill (agentskills.io format) using the Flagsmith CLI, record token count | B1 | skills/ | Skill completes the job | | todo | |

## Submission (everyone)
| ID | Task | Owner | Status |
|---|---|---|---|
| S1 | Every member registered on WeMakeDevs | | todo |
| S2 | Find the submission form location | | todo |
| S3 | Record demo video (3 PM), script in PLAN.md section 15 | | todo |
| S4 | Make repo public, check no secrets in history | | todo |
| S5 | Submit by 6 PM IST, list only tracks that work | | todo |
