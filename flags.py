import atexit
import os

from dotenv import load_dotenv
from flagsmith import Flagsmith

FLAG = "alert_order"
VARIANTS = ("control", "ranked")
EV_CLICK = "alert_click"
EV_CRIT = "critical_open"

load_dotenv()


def make_client():
    fs = Flagsmith(environment_key=os.environ["FLAGSMITH_ENV_KEY"], enable_events=True)
    atexit.register(fs.close)
    return fs


def variant_for(fs, vid):
    flag = fs.get_experiment_flag(FLAG, identifier=vid)
    return flag.value if flag.value in VARIANTS else "control"


def track_open(fs, vid, alert):
    fs.track_event(EV_CLICK, identifier=vid, metadata={"alert": alert["id"], "sev": alert["sev"]})
    if alert["sev"] == "critical":
        fs.track_event(EV_CRIT, identifier=vid, metadata={"alert": alert["id"]})
