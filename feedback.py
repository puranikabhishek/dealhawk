"""👍 Ratings: one tap on a deal teaches DealHawk what to show more or less of. No AI, no cost."""
import html
import re
import time

VOTES = {"g": ("🔥 Great", 2.0), "o": ("👌 OK", 0.5), "b": ("👎 Skip", -2.0)}
SHARE = {"type": 1.0, "store": 0.4, "cat": 0.2}   # how much one vote moves each trait
HIDE_AT = -4.0                                    # two skips of the same kind of product hide it
KEEP = 14 * 86400


def traits(d, types):
    tl = (d.get("title") or "").lower()
    kind = d.get("wish") or d.get("watch") or next(
        (t for t in types if re.search(rf"\b{re.escape(t)}\b", tl)), None)
    out = {"type": kind, "store": (d.get("store") or "").lower() or None, "cat": d.get("cat")}
    return {k: v for k, v in out.items() if v}


def row(fb, d, types, label=""):
    """Remember what this deal was, and return its three rating buttons."""
    fb.setdefault("items", {})[d["id"]] = {"t": traits(d, types), "ts": time.time()}
    return [{"text": f"{label}{text}", "callback_data": f"fb:{v}:{d['id']}"} for v, (text, _) in VOTES.items()]


def _apply(fb, item, vote, sign):
    w = fb.setdefault("w", {})
    for k, v in item["t"].items():
        key = f"{k}:{v}"
        w[key] = round(max(-8.0, min(8.0, w.get(key, 0) + sign * VOTES[vote][1] * SHARE[k])), 2)


def rate(fb, data):
    """Handle 'fb:g:<id>'. A second tap replaces the first vote. Returns the vote, or None."""
    try:
        _, vote, did = data.split(":", 2)
        item = fb["items"][did]
        VOTES[vote]
    except (ValueError, KeyError):
        return None
    if item.get("vote") != vote:
        if item.get("vote"):
            _apply(fb, item, item["vote"], -1)
        _apply(fb, item, vote, 1)
        item["vote"] = vote
    return vote


def ticked(markup, data):
    """The same keyboard with a ✓ on the tapped button."""
    _, _, did = data.split(":", 2)
    rows = []
    for r in markup.get("inline_keyboard", []):
        new = []
        for b in r:
            b = dict(b)
            cb = b.get("callback_data", "")
            if cb.startswith("fb:") and cb.endswith(":" + did):
                b["text"] = b["text"].replace("✓ ", "")
                if cb == data:
                    b["text"] = "✓ " + b["text"]
            new.append(b)
        rows.append(new)
    return {"inline_keyboard": rows}


def score(fb, d, types):
    w = fb.get("w", {})
    return sum(w.get(f"{k}:{v}", 0) for k, v in traits(d, types).items())


def hidden(fb, d, types):
    if d.get("watch") or d.get("steal"):
        return False
    kind = traits(d, types).get("type")
    return bool(kind) and fb.get("w", {}).get(f"type:{kind}", 0) <= HIDE_AT


def prune(fb):
    now = time.time()
    fb["items"] = {k: v for k, v in fb.get("items", {}).items() if now - v["ts"] < KEEP}


def summary(fb):
    w = sorted(fb.get("w", {}).items(), key=lambda x: -x[1])
    fmt = lambda xs: "\n".join(f"• {html.escape(k.split(':', 1)[1])}" for k, _ in xs) or "nothing yet"
    return (f"<b>You like</b>\n{fmt([x for x in w if x[1] > 0][:6])}\n\n"
            f"<b>You skip</b>\n{fmt([x for x in w[::-1] if x[1] < 0][:6])}\n\n"
            "<i>/reset_taste to start over</i>")
