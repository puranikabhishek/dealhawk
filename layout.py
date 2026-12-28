"""📐 The new look: compact cards, group topics, instant pings only for steals and stacks,
everything else in a morning and evening roundup. /layout classic puts the old way back."""
import time
from datetime import datetime
from zoneinfo import ZoneInfo

TOPICS = {"steals": "🚨 Steals", "stacks": "🧱 Stacks", "wish": "🎯 Wish List", "other": "🗂 Everything Else"}
ON = {"new": False, "st": {}}   # set once per run by use()
QUEUE_TTL = 86400


def use(cfg, st):
    ON["st"] = st
    ON["new"] = st.get("layout", cfg.get("layout", "classic")) == "new"
    return ON["new"]


def new():
    return ON["new"]


def dest(kind, private):
    """(chat id, topic id or None) for a kind of alert."""
    group = ON["st"].get("group") or {}
    if ON["new"] and kind in group.get("topics", {}):
        return group["id"], group["topics"][kind]
    return private, None


def setup(tg, msg, st):
    """/setup typed in a group: create the four topics there."""
    chat = msg.get("chat", {})
    if chat.get("type") != "supergroup" or not chat.get("is_forum"):
        return ("First make a group, turn on <b>Topics</b> in its settings, add me as admin "
                "(with Manage Topics and Pin Messages), then send /setup there.")
    group = st.get("group") or {}
    if group.get("id") != chat["id"]:
        group = {"id": chat["id"], "topics": {}}
    for kind, name in TOPICS.items():
        if kind in group["topics"]:
            continue
        r = tg("createForumTopic", chat_id=chat["id"], name=name)
        if not r.ok:
            st["group"] = group
            return "I couldn't create the topics. Make me an admin with Manage Topics, then send /setup again."
        group["topics"][kind] = r.json()["result"]["message_thread_id"]
    st["group"] = group
    st["layout"] = "new"
    return "✅ Done. Deals now land in these topics. Mute any you like. /layout classic undoes it."


def due(cfg, st, now=None):
    """The roundup slot that hasn't been sent yet (e.g. '2026-12-28-18'), else None."""
    now = now or datetime.now(ZoneInfo(cfg.get("timezone", "America/Chicago")))
    passed = [h for h in cfg.get("roundup_hours", [8, 18]) if h <= now.hour]
    if not passed:
        return None
    slot = f"{now:%Y-%m-%d}-{max(passed)}"
    return None if st.get("last_roundup") == slot else slot


def hold(queue, deals):
    now = time.time()
    have = {d["id"] for d in queue}
    queue += [{**d, "queued": now} for d in deals if d["id"] not in have]


def fresh(queue):
    """Held deals still worth sending, with their age brought up to date."""
    now = time.time()
    out = [d for d in queue if now - d.get("queued", now) < QUEUE_TTL]
    for d in out:
        if d.get("pub"):
            d["age_h"] = (now - d["pub"]) / 3600
    return out
