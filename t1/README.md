# T1: Alert ordering experiment (Flagsmith Experimentation)

Hackathon: Toggle Wars, Track 01 "Test Something Real".

## Hypothesis
A severity-ranked alert list makes analysts open an alert more often than a time-ordered list.

## Experiment
- Flag: `alert_order` (multivariate), values `control` (time order) and `ranked` (severity order with badges)
- Split: 50/50
- Metric: click on any alert
- Traffic: simulated visitors

## Setup
1. `python -m venv venv && source venv/bin/activate`
2. `pip install -r requirements.txt`
3. Create a `.env` file in `t1/` (never commit it) with:
   - `FLAGSMITH_ENV_KEY`: the client-side environment key from your Flagsmith Cloud environment
   - `SEED`: integer random seed for the simulator (default 42)
4. Create the `alert_order` multivariate flag in Flagsmith (see PLAN.md, section 5).

Full plan, timeline, demo script and submission checklist: [PLAN.md](PLAN.md).

Run instructions will be added as the app is built.
