import argparse
import csv
import json
import os
import random
import time
from datetime import datetime
from pathlib import Path

import requests
from dotenv import load_dotenv

PERSONAS = {
    "junior": {"w": 0.35, "decay": 0.80, "skill": 0.55, "noise": 0.20},
    "senior": {"w": 0.25, "decay": 0.92, "skill": 0.90, "noise": 0.08},
    "night_oncall": {"w": 0.20, "decay": 0.65, "skill": 0.70, "noise": 0.25},
    "hunter": {"w": 0.20, "decay": 0.99, "skill": 0.85, "noise": 0.03},
}


def p_open(p, sev):
    return {"critical": p["skill"], "high": 0.5 * p["skill"], "medium": p["noise"], "low": 0.5 * p["noise"]}[sev]


def cascade(rng, p, alerts):
    for k, a in enumerate(alerts):
        if k and rng.random() > p["decay"]:
            return None, k
        if rng.random() < p_open(p, a["sev"]):
            return a, k
    return None, len(alerts)


def pick_persona(rng):
    names = list(PERSONAS)
    return rng.choices(names, weights=[PERSONAS[n]["w"] for n in names])[0]


def run_one(rng, base, vid):
    s = requests.Session()
    s.cookies.set("vid", vid)
    d = s.get(f"{base}/api/alerts", timeout=10).json()
    name = pick_persona(rng)
    a, k = cascade(rng, PERSONAS[name], d["alerts"])
    if a:
        s.post(f"{base}/api/event", json={"alert_id": a["id"]}, timeout=10).raise_for_status()
    return {"vid": vid, "persona": name, "variant": d["variant"], "opened": a["id"] if a else "",
            "sev": a["sev"] if a else "", "pos": k if a else "", "scanned": k}


def summarize(rows):
    res = {}
    for v in ("control", "ranked"):
        g = [r for r in rows if r["variant"] == v]
        n = len(g)
        clk = sum(1 for r in g if r["opened"])
        crit = sum(1 for r in g if r["sev"] == "critical")
        res[v] = {"n": n, "alert_click": clk, "critical_open": crit,
                  "click_rate": round(clk / n, 4) if n else 0, "critical_rate": round(crit / n, 4) if n else 0}
    return res


def main():
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=400)
    ap.add_argument("--base", default="http://127.0.0.1:5000")
    ap.add_argument("--seed", type=int, default=int(os.environ.get("SEED", 42)))
    ap.add_argument("--delay", type=float, default=0.05)
    args = ap.parse_args()
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    rng = random.Random(args.seed)
    print(f"seed={args.seed} n={args.n} run={ts}")
    rows = []
    for i in range(args.n):
        rows.append(run_one(rng, args.base, f"sim-{ts}-{i:04d}"))
        time.sleep(args.delay)
    out = Path("results") / ts
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "sessions.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    summ = {"seed": args.seed, "n": args.n, "run": ts, "model": "cascade", "personas": PERSONAS, "local": summarize(rows)}
    (out / "summary.json").write_text(json.dumps(summ, indent=2))
    print(json.dumps(summ["local"], indent=2))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
