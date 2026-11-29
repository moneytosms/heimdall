SEV_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}

ALERTS = [
    {"id": "a01", "sev": "low", "title": "Port scan from guest Wi-Fi", "host": "GUEST-AP2", "user": "-", "mitre": "T1046", "src": "Zeek", "mins": 2},
    {"id": "a02", "sev": "medium", "title": "Impossible travel: Lagos login 40 min after Kochi", "host": "-", "user": "r.menon", "mitre": "T1078", "src": "Entra ID", "mins": 4},
    {"id": "a03", "sev": "low", "title": "Expired TLS certificate on intranet portal", "host": "INTRA-WEB1", "user": "-", "mitre": "-", "src": "Nessus", "mins": 6},
    {"id": "a04", "sev": "medium", "title": "Multiple failed SSH logins as root", "host": "BASTION-01", "user": "root", "mitre": "T1110", "src": "auditd", "mins": 9},
    {"id": "a05", "sev": "high", "title": "PowerShell launched with encoded command", "host": "HR-LT-044", "user": "a.nair", "mitre": "T1059.001", "src": "Defender", "mins": 13},
    {"id": "a06", "sev": "low", "title": "USB storage device connected", "host": "FIN-LT-012", "user": "k.das", "mitre": "T1052", "src": "EDR", "mins": 17},
    {"id": "a07", "sev": "medium", "title": "New local admin account created", "host": "DEV-VM-07", "user": "svc_build", "mitre": "T1136", "src": "Sysmon", "mins": 22},
    {"id": "a08", "sev": "critical", "title": "LSASS memory read by rundll32 (credential dumping)", "host": "FIN-DC01", "user": "SYSTEM", "mitre": "T1003.001", "src": "Defender", "mins": 26},
    {"id": "a09", "sev": "high", "title": "Outbound beacon to newly registered domain", "host": "HR-LT-044", "user": "a.nair", "mitre": "T1071", "src": "Zeek", "mins": 31},
    {"id": "a10", "sev": "medium", "title": "Mailbox rule forwards mail to external address", "host": "-", "user": "p.thomas", "mitre": "T1114.003", "src": "M365", "mins": 37},
    {"id": "a11", "sev": "critical", "title": "Shadow copies deleted with vssadmin (ransomware precursor)", "host": "FS-02", "user": "svc_backup", "mitre": "T1490", "src": "EDR", "mins": 44},
    {"id": "a12", "sev": "high", "title": "Defender real-time protection disabled", "host": "FS-02", "user": "svc_backup", "mitre": "T1562.001", "src": "Defender", "mins": 52},
]

BY_ID = {a["id"]: a for a in ALERTS}


def ordered(variant):
    if variant == "ranked":
        return sorted(ALERTS, key=lambda a: (SEV_RANK[a["sev"]], a["mins"]))
    return sorted(ALERTS, key=lambda a: a["mins"])
