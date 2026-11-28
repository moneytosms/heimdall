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
Work in progress.
