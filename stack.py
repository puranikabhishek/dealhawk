"""🧱 Stacking: promo code × discounted gift card × card cashback = what you really pay."""
import html
import re
import time
from datetime import date

N = r"(\d{1,3}(?:\.\d{2})?)"
NEW_ONLY = re.compile(r"\b(new (?:users?|customers?|members?|accounts?)|first[- ](?:\d+ )?(?:orders?|rides?|time))\b", re.I)
N4 = r"(\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\d{1,5}(?:\.\d{2})?)"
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
    """Gift cards you can buy now: {brand: (pay, value, checked, buy link, name)}. Old and sold-out ones are left out."""
    out = {}
    for k, r in (state.get("card_rates") or {}).items():  # any store's card, from fresh deal posts
        b = cfg.get("brands", {}).get(k, {})
        out[k] = (r["pay"], r["value"], str(date.fromtimestamp(r["ts"])), r["link"], b.get("name", k.title()), with_code(r))
    for key, b in cfg.get("brands", {}).items():
        if state.get("stock", {}).get(key, {}).get("status", "ok") != "ok":
            continue  # no point stacking on a card you can't buy
        pay, value, checked = b["pay"], b["value"], str(b["checked"])
        live = state.get("prices", {}).get(key)
        if live and live["checked"] > checked:
            pay, value, checked = live["pay"], live["value"], live["checked"]
        if (date.today() - date.fromisoformat(checked)).days <= 45:
            if key not in out or pay / value <= out[key][0] / out[key][1]:
                out[key] = (pay, value, checked, b["steps"][0][1], b["name"], "")
    return out


ORDER_WIDE = re.compile(r"\$\s?\d+(?:\.\d{2})?\s?\+|or more|\borders?\b|\bpurchases?\b|sitewide|entire", re.I)


def message(offer, d, rate, cashback, link):
    e = html.escape
    order, saved = best_order(offer)
    pay, value, checked, card_link, name, card_code = rate
    real, total = cost(order, saved, pay, value, cashback)
    code = (d.get("codes") or [None])[0]
    promo = f"${offer[1]:,.0f} off ${offer[2]:,.0f}+" if offer[0] == "flat" else \
        f"{offer[1]:.0f}% off" + (f" (max ${offer[3]:,.0f})" if offer[3] else "")
    steps = [f'<a href="{e(card_link, quote=True)}">Gift card: ${value:,.0f} for ${pay:,.2f}</a>{card_code}, then load it',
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
        [f"🧱 <b>STACK · {total}% off</b>", f"<b>{e(name)}</b>",
         receipt([(f"Order", f"${order:,.2f}"), (promo, f"-${saved:,.2f}"),
                  ("Gift card discount", f"-${(order - saved) * (1 - pay / value):,.2f}")]
                 + ([(f"{cashback:g}% card cashback", f"-${(order - saved) * pay / value * cashback / 100:,.2f}")] if cashback else []),
                 ("YOU PAY", f"${real:,.2f}")),
         "<i>Before tax, fees and tip.</i>"]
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
    stores = {**{k: b["match"] for k, b in cfg.get("brands", {}).items()}, **(cfg.get("stores") or {})}
    # whatever gift card is discounted today, look for a coupon at that same store
    extra = sorted((k for k in known if k not in cfg.get("brands", {})), key=lambda k: known[k][0] / known[k][1])
    feeds = cfg.get("promo_feeds", []) + [
        f"https://slickdeals.net/newsearch.php?q={k.replace(chr(39), '').replace(' ', '+')}+off&searcharea=deals&searchin=first&sort=newest&rss=1"
        for k in extra[: cfg.get("extra_store_searches", 5)]]
    for url in feeds:
        entries = dh.fetch_feed(url)
        dh.log(f"  stack feed: {len(entries)} posts · {url.split('q=')[-1].split('&')[0]}")
        for entry in entries:
            if sent >= cfg.get("stacks_per_run", 2):
                break
            d = dh.to_deal(entry, "stack")
            key = next((k for k in find_stores(d["title"], stores) if k in known), None)
            if not key or d["id"] in seen or re.search(r"gift ?card", d["title"], re.I):
                skip("no gift card to pair it with")
                continue
            if d["age_h"] is None or d["age_h"] > cfg.get("live_max_age_hours", 48):
                skip("too old", d["title"])
                continue
            offer = parse_offer(d["title"]) or parse_offer(d["plain"])
            if offer and key not in cfg["brands"] and not ORDER_WIDE.search(d["title"]):
                offer = None  # "$50 off a $299 headset" is a product price, not a coupon
            if not offer:
                skip("no readable offer", d["title"])
                continue
            src, _ = dh.source_check(d["thread"])
            if src == "dead":
                skip("expired", d["title"])
                continue
            if dh.send_text(message(offer, d, known[key], cashback, d["thread"]), dry, topic="stacks"):
                seen[d["id"]] = now
                sent += 1
    dh.log(f"  stack: {sent} sent, known gift cards {sorted(known)}, skipped {why}")
    state["stacked"] = {k: v for k, v in seen.items() if now - v < 30 * 86400}
    return sent


# ───────────────────────── product stacks: any store, any mix of savings ─────────────────────────
BANK = re.compile(r"\b(chase|amex|american express|citi|capital one|bank of america|bofa|wells fargo|paypal) (?:card )?offers?\b", re.I)
LAYERS = [  # (key, pattern, step)
    ("clip", re.compile(r"\bclip'?\b(?! any\b)(?![^.]{0,25}if (?:visible|available))|w/ coupon\b", re.I), "Clip the coupon on the product page"),
    ("ss", re.compile(r"\bs&s\b|subscribe ?(?:&|and) ?save", re.I), "Pick Subscribe & Save (you can cancel after it ships)"),
    ("rebate", re.compile(r"\$\s?\d+[^.$]{0,25}\brebate\b|\bafter rebate\b", re.I), "Send in the rebate after you buy"),
    ("bogo", re.compile(r"\bbogo\b|buy (?:one|1),? get (?:one|1)", re.I), "Buy one, the second is free"),
]
NAMES = {"clip": "coupon", "ss": "Subscribe & Save", "rebate": "rebate", "bogo": "buy one get one",
         "code": "promo code", "bank": "card offer", "card": "gift card"}


def with_code(r):
    return f" with code <code>{html.escape(r['code'])}</code>" if r.get("code") else ""


def find_stores(text, stores):
    return [k for k, rx in (stores or {}).items() if re.search(rx, text, re.I)]


def card_for(d, stores, card_rates):
    """(store, rate) when there's a live discounted gift card for the store selling this, else None."""
    for k in find_stores(re.sub(r"^.*\bvia\b", "", d.get("store") or "", flags=re.I), stores):
        if k in (card_rates or {}):
            return k, card_rates[k]
    return None


def enrich(d):
    """Work out the regular price when the post spells it out in words; forget prices on storewide sales."""
    text = d.get("title", "") + " " + d.get("plain", "")
    if re.search(r"\bup to \d+% off", d.get("title", ""), re.I):
        return {**d, "price": None, "reg": None}
    price, reg = d.get("price"), d.get("reg")
    if price and not reg:
        if m := re.search(rf"(?:down from|from (?:our last mention of|a list price of)|reg(?:ularly|\.)|\bwas)\s+\$\s?{N4}", text, re.I):
            reg = float(m.group(1).replace(",", ""))
        elif m := re.search(rf"\$\s?{N4} list price", text, re.I):
            reg = float(m.group(1).replace(",", ""))
        elif m := re.search(rf"on sale for \*?\$\s?{N4}\*? - ", text, re.I):
            reg = float(m.group(1).replace(",", ""))
    if price and reg and price < reg <= price * 10:
        return {**d, "reg": reg, "pct": round(100 * (1 - price / reg))}
    return {**d, "reg": None if not reg or not price or reg <= price else reg}


def layers(d, stores=None, card_rates=None):
    """Every separate saving on this deal, in the order you'd use them."""
    text = d.get("title", "") + " " + d.get("plain", "")
    out = []
    if m := BANK.search(text):
        out.append(("bank", f"Turn on the {m.group(1).title()} offer first, and pay with that card"))
    card = card_for(d, stores, card_rates)
    if card and not out and d.get("price"):  # a card offer needs that card at checkout, so it can't mix with a gift card
        k, r = card
        out.append(("card", f'<a href="{html.escape(r["link"], quote=True)}">Buy a {html.escape(k.title())} gift card</a>: '
                            f"${r['value']:,.0f} for ${r['pay']:,.2f}{with_code(r)}"))
    out += [(k, step) for k, rx, step in LAYERS if rx.search(text)]
    if d.get("codes"):
        out.append(("code", f"Enter code <code>{html.escape(d['codes'][0])}</code> at checkout"))
    return out


def real_cost(d, rate, cashback=0.0):
    return round(d["price"] * rate["pay"] / rate["value"] * (1 - cashback / 100), 2)


def store_line(d, card_rates, stores=None):
    """One line under a normal deal: what it costs if you pay with that store's discounted gift card."""
    hit = card_for(d, stores, card_rates) if d.get("price") else None
    if not hit or BANK.search(d.get("title", "") + " " + d.get("plain", "")):
        return ""
    k, r = hit
    return (f'➕ <a href="{html.escape(r["link"], quote=True)}">Stack a {html.escape(k.title())} gift card</a>: '
            f"real cost ~<b>${real_cost(d, r):,.2f}</b>")


def worth_it(d, found):
    """Good enough for its own alert? Two or more savings, or a sale you care about plus a gift card."""
    keys = [k for k, _ in found]
    if d.get("price") and d["price"] < 10:
        return False  # pocket change
    deep = (d.get("pct") or 0) >= 30
    if len(keys) >= 2:
        return deep or "card" in keys or "bank" in keys or bool(d.get("wish") or d.get("watch"))
    return keys == ["card"] and (deep or bool(d.get("wish") or d.get("watch")))


def receipt(rows, total):
    """Aligned like a till receipt. 30 characters fits a phone."""
    w = 30
    line = lambda a, b: f"{a[:w - len(b) - 1]:<{w - len(b)}}{b}"
    return "<pre>" + html.escape("\n".join([line(*r) for r in rows] + ["─" * w, line(*total)])) + "</pre>"


def product_parts(d, found, name, stores, card_rates, cashback, proof):
    """Caption + buttons for a stack card."""
    e, usd = html.escape, lambda x: f"${x:,.2f}"
    keys = [k for k, _ in found]
    hit = card_for(d, stores, card_rates) if "card" in keys else None
    price, pay, rows = d.get("price"), None, []
    if price:
        pay = price
        if d.get("reg") and d["reg"] > price:
            rows.append(("Regular price", usd(d["reg"])))
        before = [NAMES[k].replace("promo ", "").replace("Subscribe & Save", "S&S") for k in keys if k in ("clip", "code", "ss")]
        rows.append(("After " + " + ".join(before) if before else "Sale price", usd(price)))
        if hit:
            k, r = hit
            pay = round(price * r["pay"] / r["value"], 2)
            rows.append((f"{k.title()} gift card", f"-{usd(price - pay)}"))
        if cashback and "bank" not in keys:
            back = round(pay * cashback / 100, 2)
            pay = round(pay - back, 2)
            rows.append((f"{cashback:g}% card cashback", f"-{usd(back)}"))
    base = d["reg"] if d.get("reg") and price and d["reg"] > price else None
    off = f" · {round(100 * (1 - pay / base))}% off" if base else ""
    steps = [s for _, s in found] + (["Pay with the gift card balance"] if hit else [])
    lines = [f"🧱 <b>STACK{off}</b>", f"<b>{e(name)}</b>",
             " · ".join(x for x in [e(d.get("store") or ""), proof] if x)]
    if len(rows) > 1:
        lines.append(receipt(rows, ("YOU PAY", usd(pay))))
    elif price and "bogo" not in keys:
        lines.append(f"💰 <b>{usd(price)}</b> with {e(' + '.join(NAMES[k] for k in keys if k != 'bank') or 'the sale')}")
    lines += [f"{i}. {s}" for i, s in enumerate(steps, 1)]
    small = []
    if "bank" in keys:
        small.append("Card offers are targeted, so check yours.")
    if "rebate" in keys and price:
        small.append("Rebate may not be in the price shown.")
    if hit:
        small.append("Gift cards come in set amounts.")
    if re.search(r"\bymmv\b", d.get("title", "") + d.get("plain", ""), re.I):
        small.append("May vary by account or store.")
    if small:
        lines.append(f"<i>{' '.join(small)}</i>")
    kb = [[{"text": "🛒 Buy", "url": d["buy"]}]]
    if hit:
        kb.append([{"text": f"💳 {hit[0].title()} gift card", "url": hit[1]["link"]}])
    if d.get("codes"):
        kb.append([{"text": f"📋 Copy {d['codes'][0]}", "copy_text": {"text": d["codes"][0]}}])
    return "\n".join(x for x in lines if x), {"inline_keyboard": kb}
