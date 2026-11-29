# Heimdall

Security alert triage dashboard tested with Flagsmith Experimentation.
Hackathon: Toggle Wars (WeMakeDevs x Flagsmith). One project entered in several tracks.

## Tracks
| Track | What in this repo covers it |
|---|---|
| T1 Test Something Real | A/B test of alert ordering: `control` (time order) vs `ranked` (severity order) |
| T2 AI Agents and Feature Flags | `agent/`: prompt-to-experiment tool with human approval (planned) |
| T3 Build on Open Source Flagsmith | `docker-compose.yml`: self-hosted Flagsmith (planned) |
| T4 Flagsmith Agent Skills | `skills/`: Agent Skill using the Flagsmith CLI (planned) |

## Hypothesis (T1)
A severity-ranked alert list makes analysts open an alert more often than a time-ordered list.

## Experiment (T1)
- Flag: `alert_order` (multivariate), values `control` and `ranked`
- Split: 50/50
- Metric: click on any alert
- Traffic: simulated visitors

## Setup
1. `python -m venv venv && source venv/bin/activate`
2. `pip install -r requirements.txt`
3. Create a `.env` file in the repo root (never commit it) with:
   - `FLAGSMITH_ENV_KEY`: the client-side environment key from your Flagsmith Cloud environment
   - `SEED`: integer random seed for the simulator (default 42)
4. Create the `alert_order` multivariate flag in Flagsmith (see PLAN.md, section 8).

Run instructions will be added as the app is built.

Task list for the team: [TASKS.md](TASKS.md).

Full plan for all tracks, timeline, demo script and submission checklist: [PLAN.md](PLAN.md).
