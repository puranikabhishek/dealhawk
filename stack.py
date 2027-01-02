"""🧱 Stacking: promo code × discounted gift card × card cashback = what you really pay."""
import html
import re
import time
from datetime import date

N = r"(\d{1,3}(?:\.\d{2})?)"
NEW_ONLY = re.compile(r"\b(new (?:users?|customers?|members?|accounts?)|first[- ](?:\d+ )?(?:orders?|rides?|time))\b", re.I)
TARGETED = re.compile(r"\b(targeted|ymmv|select (?:accounts|users|members))\b", re.I)


def parse_offer(text):
    """('flat'|'pct', off, minimum, cap) from '$15 off $25+' or '40% off up to $10'; else None."""
    if m := re.search(rf"\$\s?{N}\s+off\s+(?:(?:your |an? )?(?:next )?(?:orders? )?(?:of |over )?)?\$\s?{N}", text, re.I):
        off, mn = float(m.group(1)), float(m.group(2))
        return ("flat", off, mn, off) if 0 < off < mn else None
    if m := re.search(r"\b(\d{1,2})\s?%\s?off\b", text, re.I):
        pct = float(m.group(1))
        cap = re.search(rf"(?:up to|max(?:imum)?(?: of)?)\s*\$\s?{N}", text, re.I)
        mn = re.search(rf"\$\s?{N}\s*(?:\+|or more|minimum|min\b)", text, re.I)
        return ("pct", pct, float(mn.group(1)) if mn else 0.0, float(cap.group(1)) if cap else None)
    return None


def best_order(offer):
    """The order size where the promo works hardest, and the dollars it takes off there."""
    kind, off, mn, cap = offer
    if kind == "flat":
        return mn, off
    order = max(mn, cap / (off / 100) if cap else 30.0)
    saved = order * off / 100
    return order, min(saved, cap) if cap else saved


def cost(order, saved, pay, value, cashback=0.0):
    """Real dollars out of pocket, and the total percent off. Fees and tips not included."""
    real = (order - saved) * (pay / value) * (1 - cashback / 100)
    return round(real, 2), round(100 * (1 - real / order))


def rates(cfg, state):
    """Gift card prices we know: {brand: (pay, value, checked)}. Old and sold-out ones are left out."""
    out = {}
    for key, b in cfg.get("brands", {}).items():
        if state.get("stock", {}).get(key, {}).get("status", "ok") != "ok":
            continue  # no point stacking on a card you can't buy
        pay, value, checked = b["pay"], b["value"], str(b["checked"])
        live = state.get("prices", {}).get(key)
        if live and live["checked"] > checked:
            pay, value, checked = live["pay"], live["value"], live["checked"]
        if (date.today() - date.fromisoformat(checked)).days <= 45:
            out[key] = (pay, value, checked)
    return out


def message(brand, offer, d, rate, cashback, link):
    e = html.escape
    order, saved = best_order(offer)
    pay, value, checked = rate
    real, total = cost(order, saved, pay, value, cashback)
    code = (d.get("codes") or [None])[0]
    promo = f"${offer[1]:,.0f} off ${offer[2]:,.0f}+" if offer[0] == "flat" else \
        f"{offer[1]:.0f}% off" + (f" (max ${offer[3]:,.0f})" if offer[3] else "")
    steps = [f'<a href="{e(brand["steps"][0][1], quote=True)}">Gift card: ${value:,.0f} for ${pay:,.2f}</a> and load it',
             f"Enter code <code>{e(code)}</code>" if code else
             f'<a href="{e(link, quote=True)}">Claim the promo</a>',
             "Order and pay with the gift card balance"]
    if cashback:
        steps[0] += f" (buy it with your {cashback:g}% card)"
    text = d.get("title", "") + " " + d.get("plain", "")
    warn = []
    if NEW_ONLY.search(text):
        warn.append("new users only")
    if TARGETED.search(text):
        warn.append("targeted, may not show for you")
    return "\n".join(
        [f"🧱 <b>STACK: {e(brand['name'])} · {total}% off</b>",
         f"${order:,.0f} order → <b>you really pay ${real:,.2f}</b>",
         f"<i>{e(promo)} + gift card. Before fees and tip.</i>", ""]
        + [f"{i}. {s}" for i, s in enumerate(steps, 1)]
        + ([f"\n⚠️ {e(', '.join(warn))}"] if warn else [])
        + [f"<i>Gift card price last seen {date.fromisoformat(checked):%b %-d}</i>"])


def run(dh, cfg, state, cashback, dry):
    """Find fresh promos for brands we have gift card prices for; send the stacked result."""
    known = rates(cfg, state)
    seen = state.setdefault("stacked", {})
    now, sent = time.time(), 0
    why = {}

    def skip(reason, title=""):
        why[reason] = why.get(reason, 0) + 1
        if reason in ("no readable offer", "too old", "expired"):
            dh.log(f"    stack skip ({reason}): {title[:80]}")
    for url in cfg.get("promo_feeds", []):
        entries = dh.fetch_feed(url)
        dh.log(f"  stack feed: {len(entries)} posts · {url.split('q=')[-1].split('&')[0]}")
        for entry in entries:
            if sent >= cfg.get("stacks_per_run", 2):
                break
            d = dh.to_deal(entry, "stack")
            key = next((k for k in known if re.search(cfg["brands"][k]["match"], d["title"], re.I)), None)
            if not key or d["id"] in seen or re.search(r"gift ?card", d["title"], re.I):
                skip("not an Uber/DoorDash/Grubhub promo")
                continue
            if d["age_h"] is None or d["age_h"] > cfg.get("live_max_age_hours", 48):
                skip("too old", d["title"])
                continue
            offer = parse_offer(d["title"]) or parse_offer(d["plain"])
            if not offer:
                skip("no readable offer", d["title"])
                continue
            src, _ = dh.source_check(d["thread"])
            if src == "dead":
                skip("expired", d["title"])
                continue
            if dh.send_text(message(cfg["brands"][key], offer, d, known[key], cashback, d["thread"]), dry, topic="stacks"):
                seen[d["id"]] = now
                sent += 1
    dh.log(f"  stack: {sent} sent, known gift cards {sorted(known)}, skipped {why}")
    state["stacked"] = {k: v for k, v in seen.items() if now - v < 30 * 86400}
    return sent


def store_line(d, store_rates):
    """For a store deal: what it costs if you pay with a discounted gift card for that store."""
    store = (d.get("store") or "").strip().lower()
    r = store_rates.get(store)
    if not r or not d.get("price") or time.time() - r["ts"] > 2 * 86400:
        return ""
    real = d["price"] * r["pay"] / r["value"]
    return (f'➕ <a href="{html.escape(r["link"], quote=True)}">Stack a {html.escape(store.title())} gift card</a>: '
            f"real cost ~<b>${real:,.2f}</b>")
