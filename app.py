import uuid

from flask import Flask, jsonify, render_template, request

from alerts import BY_ID, ordered
from flags import VARIANTS, make_client, track_open, variant_for

app = Flask(__name__)
fs = make_client()


def get_vid():
    return request.cookies.get("vid") or f"v-{uuid.uuid4().hex[:12]}"


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/alerts")
def api_alerts():
    vid = get_vid()
    prev = request.args.get("preview")
    if prev in VARIANTS:
        res = jsonify({"variant": prev, "preview": True, "alerts": ordered(prev)})
        return res
    var = variant_for(fs, vid)
    res = jsonify({"variant": var, "preview": False, "alerts": ordered(var)})
    res.set_cookie("vid", vid, max_age=86400, samesite="Lax")
    return res


@app.post("/api/event")
def api_event():
    vid = request.cookies.get("vid")
    a = BY_ID.get((request.get_json(silent=True) or {}).get("alert_id"))
    if not vid or not a:
        return jsonify({"ok": False}), 400
    track_open(fs, vid, a)
    app.logger.info("open vid=%s alert=%s sev=%s", vid, a["id"], a["sev"])
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(port=5000)
