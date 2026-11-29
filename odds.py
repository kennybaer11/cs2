"""Store Betano's CS2 round lines.

    python odds.py --dry-run     # print what would be stored
    python odds.py               # store every round line of matches still to start
    python odds.py --game valorant   # Valorant's, into cs2.val_event/val_odds (stored only)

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
    ap.add_argument("--game", choices=["cs2", "valorant"], default="cs2")
    args = ap.parse_args()
    region = {"cs2": "Counter Strike", "valorant": "Valorant"}[args.game]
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
            rows = betano.event_odds(e)
        except betano.Blocked as err:
            log.error("Betano refused: %s - stopping", err)
            return 1
        kinds = Counter(r["market"] for r in rows)
        log.info("%s  %s - %s  [%s]  %s", e["kickoff"].strftime("%d.%m %H:%M"), e["team1"],
                 e["team2"], e["league"], dict(kinds) or "no round lines")
        if conn and rows:
            db.save_odds(conn, "betano", e, rows, game=args.game)
    return 0


if __name__ == "__main__":
    sys.exit(main())
