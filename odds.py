"""Store Betano's CS2 round lines.

    python odds.py --dry-run     # print what would be stored
    python odds.py               # store every round line of matches still to start
    python odds.py --game valorant   # Valorant's, into cs2.val_event/val_odds (stored only)
    python odds.py --game lol        # League of Legends / Dota 2: every market,
    python odds.py --game dota2      #   unparsed, into cs2.esport_odds only

Every game's full market list also goes to cs2.esport_event/esport_odds as
Betano names it (match winner, series score, pistol rounds, player kills, ...),
to check later whether any market is mispriced.

Lines stop changing at kickoff: a started match is no longer listed, so its
last stored price is the closing one.
"""

import argparse
import logging
import sys
from collections import Counter

from dotenv import load_dotenv

from cs2 import betano

log = logging.getLogger("odds")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--game", choices=["cs2", "valorant", "lol", "dota2"], default="cs2")
    args = ap.parse_args()
    region = {"cs2": "Counter Strike", "valorant": "Valorant", "lol": "League of Legends",
              "dota2": "DOTA 2"}[args.game]
    rounds = args.game in ("cs2", "valorant")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    load_dotenv()
    conn = None
    if not args.dry_run:
        from cs2 import db
        conn = db.connect()
    try:
        events = [e for lg in betano.leagues(region) for e in betano.league_events(lg)]
    except betano.Blocked as e:
        log.error("Betano refused: %s", e)
        return 1
    log.info("%d %s matches to start", len(events), region)
    for e in events:
        try:
            markets = betano.event_markets(e)
        except betano.Blocked as err:
            log.error("Betano refused: %s - stopping", err)
            return 1
        raw = betano.raw_rows(markets)
        rows = betano.event_odds(e, markets) if rounds else []
        kinds = Counter(r["market"] for r in rows)
        log.info("%s  %s - %s  [%s]  %d markets  %s", e["kickoff"].strftime("%d.%m %H:%M"), e["team1"],
                 e["team2"], e["league"], len(markets), dict(kinds) if rounds else "")
        if conn and rows:
            db.save_odds(conn, "betano", e, rows, game=args.game)
        if conn and raw:
            db.save_raw(conn, "betano", e, raw, game=args.game)
    return 0


if __name__ == "__main__":
    sys.exit(main())
