"""💸 Savings steps: step-by-step gift card savings, plus live gift card deals. Uses $0 feeds only."""
import html
import re
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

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


def card_offer(title, text=""):
    """Like gift_price, but also reads '15% off Home Depot gift cards'. Bonus-card promos are left out."""
    if re.search(r"bonus|promo(?:tional)? (?:card|credit)", title, re.I):
        return None
    if got := gift_price(title, text):
        return got
    m = re.search(r"(?<!up to )\b(\d{1,2})\s?% off\b", title, re.I)
    if m and re.search(r"gift ?card", title, re.I) and 5 <= int(m.group(1)) <= 40 and not re.search(r"\$", title):
        return 100.0 - int(m.group(1)), 100.0
    return None


def sale_window(title, today):
    """(start, end) from '1/3-1/9' or 'thru 1/9' in a title; either side may be None."""
    def day(mo, d):
        try:
            x = date(today.year, int(mo), int(d))
        except ValueError:
            return None
        return min((x + timedelta(days=365 * k) for k in (-1, 0, 1)), key=lambda y: abs(y - today))  # Dec posts about Jan
    md = r"(\d{1,2})/(\d{1,2})(?:/\d{2,4})?"
    if m := re.search(rf"\b{md}\s*(?:-|–|to|thru|through)\s*{md}\b", title, re.I):
        return day(m.group(1), m.group(2)), day(m.group(3), m.group(4))
    if m := re.search(rf"\b(?:thru|through|until|ends?|exp(?:ires)?)\s+{md}\b", title, re.I):
        return None, day(m.group(1), m.group(2))
    if m := re.search(rf"\b(?:starts?|starting|begins?)\s+(?:on\s+)?{md}\b", title, re.I):
        return day(m.group(1), m.group(2)), None
    return None, None


def card_brands(title, stores):
    """Whose gift card is it? 'Best Buy: $100 Chipotle Gift Card $85' is Chipotle, not Best Buy."""
    m = re.search(r"e?-?gift ?cards?", title, re.I)
    if not m:
        return []
    before = re.split(r":|\bhas\b", title[:m.start()])[-1]
    after = re.split(r"\b(?:at|from|via)\b", title[m.end():])[0]
    return stack.find_stores(before, stores) or stack.find_stores(after, stores)


def update_card_rates(dh, cfg, state, posts, now, tz):
    """state['card_rates']: the best live gift card discount per store, re-checked every run."""
    stores = {**{k: b["match"] for k, b in cfg["brands"].items()}, **(cfg.get("stores") or {})}
    keep = cfg.get("rate_max_age_days", 5) * 86400
    today = datetime.fromtimestamp(now, tz).date()
    pool = {(k, r["id"]): r for k, r in state.get("card_rates", {}).items() if "end" in r}
    for d in posts:
        got = card_offer(d["title"], d["plain"])
        if not got or d["age_h"] is None or "expired" in d["tl"] or pct(*got) < cfg.get("rate_min_pct", 5):
            continue
        code = (d.get("codes") or [None])[0]
        if not code and re.search(r"\bcode\b", d["title"], re.I):
            continue  # needs a code the post doesn't spell out
        start, end = sale_window(d["title"], today)
        for k in card_brands(d["title"], stores):
            pool.setdefault((k, d["id"]), {"id": d["id"], "pay": got[0], "value": got[1], "thread": d["thread"],
                                          "ts": now - d["age_h"] * 3600, "d": d, "code": code,
                                          "start": start and start.isoformat(), "end": end and end.isoformat()})
    out, dead, checks = {}, state.setdefault("dead_rates", {}), 0
    for (k, rid), r in sorted(pool.items(), key=lambda x: x[1]["pay"] / x[1]["value"]):
        if k in out or now - r["ts"] > keep or now - dead.get(rid, 0) < 43200 or checks >= 25:
            continue
        if (r["start"] and today.isoformat() < r["start"]) or (r["end"] and today.isoformat() > r["end"]):
            continue  # announced early, or already over
        checks += 1
        src, page = dh.source_check(r["thread"])
        link = r.get("link") or (dh.find_store_link(r["d"], page) if src != "dead" else None)
        if src == "dead" or not link or dh.check_store(link)[0] in ("oos", "dead"):
            dead[rid] = now
            continue
        out[k] = {x: r[x] for x in ("id", "pay", "value", "thread", "ts", "code", "start", "end")} | {"link": link}
    state["card_rates"] = out
    state["dead_rates"] = {i: t for i, t in dead.items() if now - t < 86400}
    dh.log(f"  gift card discounts live: { {k: f'{pct(r['pay'], r['value'])}%' for k, r in out.items()} }")


def pct(pay, value):
    return round(100 * (1 - pay / value))


# ── stock: nothing is called buyable without a fresh sign that it is ──
OK_FOR, OUT_FOR = 2 * 86400, 14 * 86400  # how long an "in stock" / "sold out" sign is trusted
SAYS_OUT = re.compile(r"no longer available|not available|unavailable|out of stock|sold out|\boos\b|stopped selling|pulled|removed", re.I)
SAYS_IN = re.compile(r"back in stock|in stock|available|selling again|\bback\b", re.I)
IN_STORE = re.compile(r"in[- ](?:club|store|warehouse)|\bstores?\b|\bclubs?\b", re.I)


def blog_signals(cfg, text, tz):
    """{brand: (ok, ts)} from dated lines like 'Update 1/1/27: DoorDash back in stock'. Online stock only."""
    out = {}
    for m in re.finditer(r"Update\s+(\d{1,2})/(\d{1,2})/(\d{2,4})\s*:?\s*(.{0,200}?)(?=Update\s+\d|$|\n)", text, re.I):
        mo, day, yr = int(m.group(1)), int(m.group(2)), int(m.group(3)) % 100 + 2000
        try:
            ts = datetime(yr, mo, day, tzinfo=tz).timestamp()
        except ValueError:
            continue
        for part in re.split(r"[.;,]|\bbut\b", m.group(4)):
            ok = False if SAYS_OUT.search(part) else True if SAYS_IN.search(part) else None
            if ok is None or IN_STORE.search(part):
                continue
            for k, b in cfg["brands"].items():
                if re.search(b["match"], part, re.I) and ts > out.get(k, (None, 0))[1]:
                    out[k] = (ok, ts)
    return out


def update_stock(dh, cfg, state, now, tz):
    """Refresh state['stock'] for each brand. The store's own page beats everything; newest sign wins after that."""
    stock, brands = state.setdefault("stock", {}), cfg["brands"]

    def note(key, ok, ts, src):
        s = stock.setdefault(key, {})
        if ts > s.get("ts", 0):
            s.update(ok=ok, ts=ts, src=src)

    for key, live in state.get("prices", {}).items():  # a fresh Costco post on Slickdeals
        if key in brands:
            y, m, d = map(int, live["checked"].split("-"))
            note(key, True, live.get("ts") or datetime(y, m, d, tzinfo=tz).timestamp(), "Slickdeals")
    if page := cfg.get("stock_page"):
        try:
            r = dh.HTTP.get(page, timeout=20)
            body = dh.body_region(r.text[:1_500_000])[0] if r.status_code == 200 else ""
        except Exception:
            body = ""
        text = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</(?:p|div|h\d|li)>|<br\s*/?>", "\n", body)))
        found = blog_signals(cfg, text, tz)
        dh.log(f"  stock blog: {'read' if body else 'no answer'}, {found}")
        for key, (ok, ts) in found.items():
            note(key, ok, ts, "Doctor of Credit")
    # Costco turns away the third request in a row, so ask about two cards per run, longest-unchecked first
    turn = sorted(brands, key=lambda k: stock.get(k, {}).get("asked", 0))[: cfg.get("store_checks_per_run", 2)]
    for i, key in enumerate(turn):
        time.sleep(4 if i else 0)
        status, why = dh.check_store(brands[key]["steps"][0][1])
        stock.setdefault(key, {})["asked"] = now
        dh.log(f"  stock {key}: {why}")
        if status in ("in_stock", "oos", "dead"):
            note(key, status == "in_stock", now, "Costco")
    for key in brands:
        s = stock.setdefault(key, {})
        s["was"], age = s.get("status"), now - s.get("ts", 0)
        s["status"] = "unsure" if "ok" not in s else \
            "ok" if s["ok"] and age <= OK_FOR else "out" if not s["ok"] and age <= OUT_FOR else "unsure"
    return stock


def price_of(key, b, state):
    live = state.get("prices", {}).get(key)
    if live and live["checked"] > str(b["checked"]):
        return live["pay"], live["value"], live["checked"]
    return b["pay"], b["value"], str(b["checked"])


def card(key, b, state, tz):
    pay, value, _ = price_of(key, b, state)
    e, s = html.escape, state["stock"][key]
    when = datetime.fromtimestamp(s["ts"], tz)
    lines = [f"<b>{e(b['name'])}: ${value:,.0f} for ${pay:,.2f} ({pct(pay, value)}% off)</b>"]
    lines += [f'{i}. <a href="{e(url, quote=True)}">{e(text)}</a>' for i, (text, url) in enumerate(b["steps"], 1)]
    lines.append(f"✅ <i>In stock at Costco, checked {when:%b %-d, %-I:%M %p}</i>" if s["src"] == "Costco" else
                 f"🟡 <i>{e(s['src'])} had it in stock {when:%b %-d}. I couldn't check Costco myself</i>")
    return "\n".join(lines)


def playbook(cfg, state, tz):
    """Full steps only for cards you can buy now; the rest get one line each."""
    by = {st: [k for k in cfg["brands"] if state["stock"][k]["status"] == st] for st in ("ok", "out", "unsure")}
    parts = ["💸 <b>SAVE ON DELIVERY</b>"] + [card(k, cfg["brands"][k], state, tz) for k in by["ok"]]

    def other(k):  # sold out at Costco, but on sale somewhere else?
        r = state.get("card_rates", {}).get(k)
        return (f'\n      👉 <a href="{html.escape(r["link"], quote=True)}">Get ${r["value"]:,.0f} for ${r["pay"]:,.2f} here instead</a>{stack.with_code(r)}'
                if r and "costco." not in r["link"] else "")
    rest = [f"❌ {html.escape(cfg['brands'][k]['name'])}: sold out at Costco{other(k)}" for k in by["out"]]
    for k in by["unsure"]:
        b = cfg["brands"][k]
        seen = date.fromisoformat(price_of(k, b, state)[2])
        rest.append(f'⚠️ <a href="{html.escape(b["steps"][0][1], quote=True)}">{html.escape(b["name"])}</a>: '
                    f"can't confirm stock, last seen {seen:%b %-d}{other(k)}")
    if rest:
        parts.append("\n".join(["<b>Not buyable right now</b>" if not by["unsure"] else "<b>Skip for now</b>", *rest,
                                "<i>I'll ping you when they're back.</i>"]))
    if by["ok"]:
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
    tz = ZoneInfo((yaml.safe_load((root / "config.yaml").read_text()) or {}).get("timezone", "America/Chicago"))
    alerted = set()
    other = [t for t in state.get("other", []) if now - t < 86400]
    posts = [dh.to_deal(x, "savings") for u in cfg.get("rate_feeds", []) for x in dh.fetch_feed(u)]
    for url in cfg.get("feeds", []):
        for entry in dh.fetch_feed(url):
            d = dh.to_deal(entry, "savings")
            posts.append(d)
            key, found = brand_of(cfg, d["title"]), gift_price(d["title"], d["plain"])
            if not found or d["id"] in seen:
                continue
            if d["age_h"] is None or d["age_h"] > cfg.get("live_max_age_hours", 48):
                continue
            start, end = sale_window(d["title"], datetime.fromtimestamp(now, tz).date())
            if start and datetime.fromtimestamp(now, tz).date() < start:
                continue  # not on sale yet; looked at again on later runs
            pay, value = found
            floor = cfg.get("min_discount_pct", 10) if key else cfg.get("other_min_pct", 15)
            if pct(pay, value) < floor or (not key and len(other) >= cfg.get("other_per_day", 3)):
                continue
            src, page = dh.source_check(d["thread"])
            link = None if src == "dead" else dh.find_store_link(d, page)
            if not link:
                continue  # no working store link, no alert
            shelf, why = dh.check_store(link)
            if shelf in ("oos", "dead"):
                dh.log(f"    gift card held, {why}: {d['title'][:60]}")
                continue  # not marked seen, so it's looked at again next run
            e = html.escape
            store = d.get("store") or "the store"
            name = cfg["brands"][key]["name"] if key else " ".join(re.sub(r"\+.*$|" + MONEY, "", d["title"]).split())[:60]
            redeem = (f'<a href="{e(cfg["brands"][key]["steps"][1][1], quote=True)}">Add the code to your account</a>'
                      if key else "Redeem the code with that brand")
            msg = (f"🆕 <b>{e(name)}: ${value:,.0f} for ${pay:,.2f} ({pct(pay, value)}% off)</b>\n"
                   f'1. <a href="{e(link, quote=True)}">Buy at {e(store)}</a>\n'
                   f"2. {redeem}\n"
                   "3. Order and pay with the balance\n"
                   + ("✅ <i>In stock</i>" if shelf == "in_stock" else "⚠️ <i>The store won't let me check stock</i>"))
            if not dh.send_text(msg, dry, topic="stacks", silent=True):
                continue
            seen[d["id"]] = now
            alerted.add(key)
            if not key:
                other.append(now)
            elif "costco." in link or store.lower() == "costco":
                prices[key] = {"pay": pay, "value": value, "checked": date.today().isoformat(), "ts": now - d["age_h"] * 3600}
    state.pop("store_rates", None)
    update_card_rates(dh, cfg, state, posts, now, tz)
    stock = update_stock(dh, cfg, state, now, tz)
    buyable = [k for k in cfg["brands"] if stock[k]["status"] == "ok"]
    stack.run(dh, cfg, state, cashback, dry)
    due = now - state.get("playbook_ts", 0) >= cfg.get("repeat_days", 7) * 86400
    if force or (due and buyable):  # the weekly list waits until something on it can be bought
        if dh.send_text(playbook(cfg, state, tz), dry, topic="stacks", silent=True):
            state["playbook_ts"] = now
            alerted.update(buyable)
    for k in buyable:  # 🔔 back in stock: once a day per brand at most, and not if it was just sent above
        if stock[k]["was"] in ("out", "unsure") and k not in alerted and now - stock[k].get("pinged", 0) > 86400:
            if dh.send_text("🔔 <b>BACK IN STOCK</b>\n\n" + card(k, cfg["brands"][k], state, tz), dry, topic="stacks"):
                stock[k]["pinged"] = now
    state["other"] = other
    state["seen"] = {k: v for k, v in seen.items() if now - v < 30 * 86400}
    if not dry:
        dh.save_json(path, state)
