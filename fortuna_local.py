"""Fortuna's CS2 lines, read by a background browser on this PC.

    python fortuna_local.py              # read and store
    python fortuna_local.py --dry-run    # read, print a summary, store nothing
    python fortuna_local.py --show       # with the browser window visible

Fortuna's API refuses Python requests (HTTP 403, "Geoblock") but answers its
own pages, so this opens the CS2 page in the Chrome installed on this PC
(Playwright drives it, no browser of its own) and runs fortuna_tab.js's reading
inside the page: the CS2 tournaments, then the market list of every pre-match
fixture in the next 7 days, one request every 2 seconds.

It never tries to get past a refusal: a page that is not Fortuna's, or an
answer that is not JSON, stops the run with nothing stored for the rest.

Every market goes to cs2.esport_event/esport_odds unparsed (bookmaker
'fortuna', game 'cs2'), as Betano's other markets do; fortuna_check.py prices
a saved list. Nothing is advised from Fortuna yet: the first use is comparing
its prices with Betano's on the same lines.
"""

import argparse
import logging
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

log = logging.getLogger("fortuna")

PAGE = "https://www.ifortuna.cz/sazeni/esport-counter-strike"

# fortuna_tab.js's reading, returning its rows instead of keeping them in the tab.
READ = """async () => {
  const API = 'https://api.ifortuna.cz/offer';
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const getJSON = async u => {
    const r = await fetch(API + u);
    if (!(r.headers.get('content-type') || '').includes('json')) throw new Error('not JSON ' + r.status + ' ' + u);
    return r.json();
  };
  const sp = s => (s || '').replace(/\\u00a0/g, ' ');
  const out = {fixtures: [], rows: [], error: null};
  try {
    const tours = (await getJSON('/structure/api/v1_0/sport/ufo:sprt:02/tournaments?categories=true&timeFilter=all')).tournaments || [];
    for (const t of tours) {
      await sleep(2000);
      const d = await getJSON('/structure/api/v1_0/tournament/' + t.id + '/matches?timeFilter=all');
      for (const f of d.fixtures || d || [])
        if (f.kind === 'PREMATCH' && f.startDatetime - Date.now() < 7 * 24 * 3600e3)
          out.fixtures.push({id: f.id, start: f.startDatetime, tour: t.name,
            path: [f.sportSeoName, f.categorySeoName, f.tournamentSeoName, f.seoName].join('/'),
            home: sp((f.participants.find(p => p.type === 'HOME') || {}).name),
            away: sp((f.participants.find(p => p.type === 'AWAY') || {}).name)});
    }
    for (const f of out.fixtures) {
      await sleep(2000);
      const ms = await getJSON('/markets/api/v1_0/fixture/' + f.id + '/markets');
      for (const m of ms) for (const o of m.outcomes || [])
        if (o.odds > 1)
          out.rows.push([f.id, m.marketTypeId.replace('ufo:mtyp:', ''), sp(m.name), sp(o.name), o.odds]);
    }
  } catch (e) { out.error = String(e.message || e); }
  return out;
}"""


def read(show: bool) -> dict:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=not show)
        try:
            page = browser.new_page(locale="cs-CZ")
            resp = page.goto(PAGE, wait_until="domcontentloaded", timeout=60_000)
            title = page.title()
            # Fortuna's refusal is a 403 page titled "Geoblock | FORTUNA GAME a.s.".
            if (not resp or resp.status >= 400 or "geoblock" in title.lower()
                    or "ifortuna.cz" not in page.url):
                return {"fixtures": [], "rows": [],
                        "error": f"page refused: HTTP {resp.status if resp else '?'}, title {title!r}"}
            page.wait_for_timeout(3000)
            return page.evaluate(READ)
        finally:
            browser.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--show", action="store_true", help="show the browser window")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    load_dotenv(Path(__file__).resolve().parent / ".env")

    got = read(args.show)
    if got.get("error"):
        log.error("Fortuna stopped the read: %s", got["error"])
    by_fixture = {}
    for fid, mtype, market, sel, odd in got["rows"]:
        by_fixture.setdefault(fid, []).append({"mtype": mtype, "market": market, "selection": sel,
                                               "line": 0, "price": odd})
    log.info("%d fixtures listed, %d with markets, %d prices", len(got["fixtures"]), len(by_fixture),
             len(got["rows"]))
    conn = None
    if not args.dry_run and by_fixture:
        from cs2 import db
        conn = db.connect()
    for f in got["fixtures"]:
        rows = by_fixture.get(f["id"])
        if not rows:
            continue
        e = {"event_id": f["id"], "kickoff": datetime.fromtimestamp(f["start"] / 1000).astimezone(),
             "league": f["tour"].strip(), "team1": f["home"], "team2": f["away"],
             "url": "https://www.ifortuna.cz/sazeni/" + f["path"] if f.get("path") else None}
        kinds = Counter(r["mtype"] for r in rows)
        log.info("%s  %s - %s  [%s]  %d prices  rounds %d, handicap %d, map winner %d, kills %d",
                 e["kickoff"].strftime("%d.%m %H:%M"), e["team1"], e["team2"], e["league"], len(rows),
                 kinds["02-06"], kinds["02-05"], kinds["02-04"], kinds["02-eh"])
        if conn:
            db.save_raw(conn, "fortuna", e, rows, game="cs2")
    if conn:
        conn.close()
    return 1 if got.get("error") and not by_fixture else 0


if __name__ == "__main__":
    sys.exit(main())
