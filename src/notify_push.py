"""Optional phone push for new notifications, via ntfy (https://ntfy.sh, free, no account).

Off unless APEX_NTFY_TOPIC is set. Install the ntfy app on the iPhone and subscribe to the same
topic; pick a long random topic name, since anyone who knows it can read the messages. Only the
notification text is sent (e.g. "no successful data collection on 2026-12-20"), never trade data.
Errors and warnings are always pushed; info messages (new paper trades, experiment results) only
when APEX_NTFY_INFO=1.
"""

import os

import requests

from store import rows

STATE_KEY = "ntfy_last_id"


def push_new(con, post=requests.post) -> int:
    topic = os.environ.get("APEX_NTFY_TOPIC")
    if not topic:
        return 0
    con.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)")
    r = con.execute("SELECT v FROM kv WHERE k = ?", (STATE_KEY,)).fetchone()
    last = int(r[0]) if r else 0
    include_info = os.environ.get("APEX_NTFY_INFO") == "1"
    sent = 0
    new = rows(con, "SELECT * FROM notifications WHERE id > ? ORDER BY id", (last,))
    for n in new:
        if n["level"] == "info" and not include_info:
            continue
        post(f"https://ntfy.sh/{topic}", data=n["message"].encode("utf-8"), timeout=15,
             headers={"Title": f"APEX {n['level']}: {n['kind']}",
                      "Priority": "high" if n["level"] == "error" else "default"})
        sent += 1
    if new:
        con.execute("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)", (STATE_KEY, str(new[-1]["id"])))
    return sent
