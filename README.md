# DealHawk 🦅

Free deal bot for Telegram. Runs every 30 minutes on GitHub Actions, triggered by a free cron-job.org timer (token expires 2027-11-02). **$0, no AI tokens.**

## What you get
- **Digest**: one card per section, each deal a full-width tap button to the store. Max 4 per section. No headphones, earbuds, air fryers or air purifiers.
- **Sections:** 🔥 Ultra Deals (65%+ off, clearance, price mistakes) · 🤖 AI Software Deals · 🔌 Electronics · 🧺 Home Appliances ·
  🎯 Wish List · 🔨 Home Upgrade Ideas · 🪴 Room Revamp (budget office makeover: frames, LED strips, puck lights, planter, cable tidy; own $8 price floor) · 🖼️ Home & Room Decor · 🌿 Patio · 🛋️ Furniture · 🏷️ Coupons & Promo Codes · 🆓 Freebies · 🎁 Giveaways
- **🚨 Price mistakes** get their own instant message with a Buy button, even overnight (silently). Only ones posted in the last 12h.
- **🚨 STEALS** — a wish-list/watchlist item at a crazy price (at or under its `steal:` price in the watchlist, or 50%+ off).
  Sent **first** in the run, its own loud card with a big **BUY NOW** button, **pinned** to the top of the chat, rings even in
  quiet hours, no waiting for votes. The pin comes off and the card flips to ❌ EXPIRED when the deal dies.
  Optional: set a `TELEGRAM_STEAL_CHAT_ID` secret (a private channel with the bot as admin) to get steals in their own chat
  with a custom ringtone.
- **Radar mode** (`--radar`, or the "radar" box on Run workflow): a fast steal-only pass over the radar + Slickdeals front-page
  feeds — no digest, no sweep. Point a second cron-job.org timer at it to check for steals between full runs.
- **🎯 Wish List + watchlist deals** each get their own **photo card**: price, list price, % off, store, how long ago it
  was posted (🟢 under 1h · 🟡 under 4h · 🟠 older), and whether it's verified live. Buttons: **🛒 Buy** (straight to the store),
  **🔎 Search** (store search for the product, a link that can't expire).
- **Cards update themselves**: every run re-checks cards sent in the last 36h. When a deal dies the card turns into
  **❌ EXPIRED** and loses its Buy button, so you never tap a dead link.
- **Sources:** Slickdeals, DealNews, TechBargains, 9to5Toys, Hip2Save, Reddit r/deals. Same deal from two
  sites shows once. Newer boards are capped at 24h old; 9to5Toys/Hip2Save posts are dropped when marked expired.
- **Buy = straight to the store.** DealHawk digs the real store link out of each post (unwrapping affiliate/short links).
  No direct store link → the deal isn't sent. Never a blog post or forum thread.
- **Real expiry checks**: Slickdeals and DealNews pages are read on every run; anything marked expired is dropped.
  DealNews links are followed to the store page for a stock check where the store allows it.
- **Wish-list radar**: Slickdeals searches for your wish-list items catch new posts within minutes. A fresh wish-list
  post needs only 2 votes instead of 5.
- Sold-out/expired deals are dropped and re-checked after 12h.

## Control it from Telegram
| Command | Does |
|---|---|
| `/add grill, dyson` | Want these (🎯 Your picks) |
| `/remove grill` | Stop wanting |
| `/block cushion` | Never show deals with this word |
| `/unblock cushion` | Undo |
| `/watch dyson v15 400` | Alert if under $400 |
| `/unwatch dyson` | Stop watching |
| `/off tools` · `/on clothing` | Toggle a category |
| `/list` | Show everything |
| `/setup` | Sent in your group: creates the Steals / Stacks / Wish List / Everything Else topics |
| `/layout classic` · `/layout new` | Old or new look |
| `/save` | Gift card savings, step by step, with links |
| `/cashback 5` | Your card's cashback %, used in stack math |
| `/taste` · `/reset_taste` | See or clear what your ratings taught it |

Commands apply on the next run (within 30 min).

## 💸 Savings steps
Discounted gift cards as numbered steps: Uber, DoorDash and Grubhub, plus any other brand at 15%+ off (3 a day max). New gift card deals are sent as they appear;
the full list repeats weekly. Edit `savings.yaml` to add brands.
**Stock check:** every run looks at Costco's page first, then Doctor of Credit updates and fresh Slickdeals posts. Only cards
with an in-stock sign from the last 2 days get full steps; sold-out or unconfirmed ones get one line, and you get a 🔔 when they return.

## 📐 New layout
Compact cards, instant pings only for steals, price mistakes and stacks, everything else in an 8 AM and 6 PM roundup.
`/layout classic` puts the old way back.

## 🧱 Stacking
Any store, any mix: sale + promo code + clip coupon + Subscribe & Save + rebate + Chase/Amex offer + discounted gift card
(+ your `/cashback`). Two or more on one deal = its own 🧱 card with a receipt and steps, up to 5 a day (`stacks_per_day`).
Gift card discounts for 31 stores (`stores:` in `savings.yaml`) are re-checked every run and paired with sales and coupons there.
A Chase/Amex offer is never mixed with a gift card, since you have to pay with that card.
Cashback sites (Rakuten etc.) are left out: they often void when you pay by gift card or use an outside code.
Promos that exist only inside your own apps can't be seen.

## 🔥 👌 👎 Ratings
Tap under any deal. Liked kinds of product move up; two 👎 on the same kind hide it (watchlist and steals still come through).
The ✓ appears on the next run (within 30 min).

## Sources
Slickdeals Frontpage, Popular, Freebies and Sweepstakes; DealNews main, Staff Picks, Electronics, Home & Garden; r/freebies. Edit `feeds` in `config.yaml` to change.

## Settings
`config.yaml`: categories, blocked words/stores, min price, quiet hours, `stock_policy` (`balanced` or `strict` = ✅ only),
`wishlist_alerts` (cards per run, vote bar, tracking window), `digest_silent` (`true` = only cards and price mistakes buzz).

## Limits
Big stores (Amazon, Costco, Walmart, Target) often block bots, so "✅ Still live" usually means the deal site says it's active, not that the store was checked. Checks happen once per run, so a deal can still die between runs.

## Manual run
Actions → DealHawk → Run workflow. Tick "Re-check" to retest deals held as sold-out/unverified.
Type `yes` in "demo" to get a sample wish-list card. Tick "Dry run" to log what would be sent without sending.
