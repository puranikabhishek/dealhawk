"""💸 Savings steps: step-by-step gift card savings, plus live gift card deals. Uses $0 feeds only."""
import html
import re
import time
from datetime import date, datetime

import yaml

import stack

MONEY = r"\$\s?(\d{1,4}(?:\.\d{2})?)"


def gift_price(title, text=""):
    """(pay, value) for a discounted gift card post, or None when it isn't clear."""
    card_word = re.search(r"gift ?card|\bgc\b", title, re.I)
    if not card_word or re.search(r"\+|\bw/|\bwith\b", title[:card_word.start()]):
        return None  # not a gift card, or a product that only comes with one
    pack = re.search(r"\b(\d)[- ]?(?:pk|pack|x)\b[^$]{0,12}" + MONEY, title, re.I)
    nums = [float(x) for x in re.findall(MONEY, title)]
    if pack:
        value = int(pack.group(1)) * float(pack.group(2))
    elif nums:
        value = nums[0]
        if bonus := re.search(r"\+\s*(?:bonus\s*)?" + MONEY, title):
            value += float(bonus.group(1))  # "$100 card + $15 bonus $100"
    else:
        return None
    # the price paid: last figure in the title, else the first "for $X" in the post
    later = nums[1:]
    pay = later[-1] if later else None
    if pay is None and (m := re.search(r"\bfor\s+" + MONEY, text, re.I)):
        pay = float(m.group(1))
    if pay is None or not 0.5 * value <= pay < value:
        return None
    return pay, value


def pct(pay, value):
    return round(100 * (1 - pay / value))


def card(key, b, state):
    live = state.get("prices", {}).get(key)
    pay, value, checked = b["pay"], b["value"], str(b["checked"])
    if live and live["checked"] > checked:
        pay, value, checked = live["pay"], live["value"], live["checked"]
    e = html.escape
    old = (date.today() - date.fromisoformat(checked)).days > 30
    lines = [f"<b>{e(b['name'])}: ${value:,.0f} for ${pay:,.2f} ({pct(pay, value)}% off)</b>"]
    lines += [f'{i}. <a href="{e(url, quote=True)}">{e(text)}</a>' for i, (text, url) in enumerate(b["steps"], 1)]
    lines.append(f"<i>Price last seen {date.fromisoformat(checked):%b %-d}{' — check before buying' if old else ''}</i>")
    return "\n".join(lines)


def playbook(cfg, state):
    parts = ["💸 <b>SAVE ON DELIVERY</b>"] + [card(k, b, state) for k, b in cfg["brands"].items()]
    parts.append("\n".join(f"• {html.escape(x)}" for x in cfg.get("extras", [])))
    return "\n\n".join(parts)


def brand_of(cfg, title):
    return next((k for k, b in cfg["brands"].items() if re.search(b["match"], title, re.I)), None)


def run(dh, root, data, dry, force=False, cashback=0.0):
    """dh = the dealhawk module (feeds, store-link finder, Telegram)."""
    cfg = yaml.safe_load((root / "savings.yaml").read_text())
    path = data / "savings.json"
    state = dh.load_json(path, {})
    seen, prices = state.setdefault("seen", {}), state.setdefault("prices", {})
    now = time.time()
    other = [t for t in state.get("other", []) if now - t < 86400]
    for url in cfg.get("feeds", []):
        for entry in dh.fetch_feed(url):
            d = dh.to_deal(entry, "savings")
            key, found = brand_of(cfg, d["title"]), gift_price(d["title"], d["plain"])
            if not found or d["id"] in seen:
                continue
            if d["age_h"] is None or d["age_h"] > cfg.get("live_max_age_hours", 48):
                continue
            pay, value = found
            floor = cfg.get("min_discount_pct", 10) if key else cfg.get("other_min_pct", 15)
            if pct(pay, value) < floor or (not key and len(other) >= cfg.get("other_per_day", 3)):
                continue
            src, page = dh.source_check(d["thread"])
            link = None if src == "dead" else dh.find_store_link(d, page)
            if not link:
                continue  # no working store link, no alert
            e = html.escape
            store = d.get("store") or "the store"
            name = cfg["brands"][key]["name"] if key else " ".join(re.sub(r"\+.*$|" + MONEY, "", d["title"]).split())[:60]
            redeem = (f'<a href="{e(cfg["brands"][key]["steps"][1][1], quote=True)}">Add the code to your account</a>'
                      if key else "Redeem the code with that brand")
            msg = (f"🆕 <b>{e(name)}: ${value:,.0f} for ${pay:,.2f} ({pct(pay, value)}% off)</b>\n"
                   f'1. <a href="{e(link, quote=True)}">Buy at {e(store)}</a>\n'
                   f"2. {redeem}\n"
                   "3. Order and pay with the balance")
            if not dh.send_text(msg, dry, topic="stacks", silent=True):
                continue
            seen[d["id"]] = now
            if not key:
                # remember store gift cards so matching store deals can show the stacked price
                brand = re.sub(r"\s*(?:e-?)?gift ?cards?.*$", "", name, flags=re.I).strip().lower()
                state.setdefault("store_rates", {})[brand] = {"pay": pay, "value": value, "link": link, "ts": now}
                other.append(now)
            elif "costco." in link or store.lower() == "costco":
                prices[key] = {"pay": pay, "value": value, "checked": date.today().isoformat()}
    stack.run(dh, cfg, state, cashback, dry)
    due = now - state.get("playbook_ts", 0) >= cfg.get("repeat_days", 7) * 86400
    if (due or force) and dh.send_text(playbook(cfg, state), dry, topic="stacks", silent=True):
        state["playbook_ts"] = now
    state["other"] = other
    state["seen"] = {k: v for k, v in seen.items() if now - v < 30 * 86400}
    if not dry:
        dh.save_json(path, state)
