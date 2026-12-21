"""Write cs2.advice - the tips - and cs2.lean from the model's prices (cs2.priced).

    python advice.py            # after price.py --store

The rules, as for the tennis tips:

  - team strength on each map is Betano's own (its map-winner price; see
    price.py), so a tip comes from the shape of the map, never from the model
    rating a team differently. From 20 Dec 2026 the model's chance on the line
    is taken as it is (BLEND = 1.0); until then it was blended 3:1 with
    Betano's own, which left the model too little room to disagree (2 tips in
    five weeks). Replayed on 40,658 settled sides since 12 Nov: blend 1.0 with
    a +5% bar gave 10 tips, +40% flat; mixing our own team ratings into the
    strength lost at every weight (-4% to -66%), so strength stays Betano's.
    From 21 Dec 2026 the bar is +1%: on 42,776 sides to 20 Dec the model's
    chance matched results at every odds level, and one tip per map at +1%
    gave 44 tips (~8 a week) at +14% flat, against 11 at +5%;
  - a tip needs EDGE (+1%) on that chance, odds between MIN_ODDS and
    MAX_ODDS, and a price on both sides of the line (to take the margin out).
    Overtime is left out: its "yes" is a 6.0 long shot;
  - each line is priced at whichever book pays more: Betano, Fortuna (read
    every 3 hours) or Chance (read on request), the others' same line read in
    the last 90 minutes (cs2/books.py); the tip names that book (book), and
    keeps Betano's match, team order and result. The model's chance and
    Betano's no-vig price stay as they were: only the odds change. From 20 Dec 2026: on 41 lines both priced on 10 Dec, taking the
    better price cut the margin from about 8.5% to 7.1%;
  - at most one tip per map: the line with the best blended edge;
  - a map whose best line has 0% to +1% (LEAN_EDGE to EDGE) gets a lean
    instead, in cs2.lean, by the same rules: on trial from 16 Dec 2026 (+1%
    to +5% until 21 Dec, when those became tips). Its
    own table keeps the tip record as it is;
  - stake: quarter Kelly on the chance blended half and half with the
    bookmaker's, scaled down above odds of 3.0, 1-10 tenths of a unit, and the
    tips on one match share the largest single stake between them.

Until kick-off a tip is rewritten each run, and one no longer advised is kept
with backed = false (withdrawn). From kick-off the database refuses changes.
"""

import os
import subprocess
import sys
from collections import defaultdict

import psycopg
from dotenv import load_dotenv

from cs2 import books

EDGE = 0.01
LEAN_EDGE = 0.0
TABLES = {"advice": "tips", "lean": "leans"}
MIN_ODDS, MAX_ODDS = 1.40, 4.50
MARKETS = ["rounds", "handicap", "team_rounds"]
BLEND = 1.0                 # the model's chance alone (0.75 until 20 Dec 2026)


def code_version():
    try:
        return subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], capture_output=True,
                              text=True, check=True,
                              cwd=os.path.dirname(os.path.abspath(__file__))).stdout.strip() or None
    except Exception:
        return None


def stake(p: float, odds: float) -> int:
    p = (p + 1 / odds) / 2
    b = odds - 1
    kelly = (p * odds - 1) / b if b > 0 else 0.0
    quarter = max(kelly, 0.0) / 4 * min(1.0, 3.0 / odds)
    return max(1, min(10, round(quarter * 100)))


CANDIDATES = """
    SELECT p.bookmaker, p.event_id, e.kickoff, e.league, e.team1, e.team2,
           p.map_num, p.market, p.team, p.side, p.line::float, p.price::float,
           p.p_model::float, o.price::float AS other
      FROM cs2.priced p
      JOIN cs2.bk_event e USING (bookmaker, event_id)
      LEFT JOIN cs2.priced o
        ON (o.bookmaker, o.event_id, o.market, o.map_num) = (p.bookmaker, p.event_id, p.market, p.map_num)
       AND ((p.market <> 'handicap' AND o.team = p.team AND o.line = p.line AND o.side <> p.side)
         OR (p.market = 'handicap' AND o.team <> p.team AND o.line = -p.line))
     WHERE e.kickoff > now() AND p.market = ANY(%s)
       AND p.m_from = 'betano'      -- strength from Betano's own map price (11 Nov 2026)"""


def write(cur, table, best, events, version):
    """Write one map's best line per map to cs2.advice or cs2.lean; withdraw what
    is no longer advised there. Returns (matches, withdrawn)."""
    # Stakes: each tip's own, then one budget per match shared in proportion.
    by_match = defaultdict(list)
    for k, t in best.items():
        t["own"] = stake(t["p"], t["odds"])
        by_match[k[:2]].append(t)
    for tips in by_match.values():
        budget, want = max(t["own"] for t in tips), sum(t["own"] for t in tips)
        for t in tips:
            t["rating"] = max(1, round(t["own"] * budget / want))

    for (bk, ev, slot), t in best.items():
        kickoff, league, t1, t2 = events[(bk, ev)]
        cur.execute(f"""
            INSERT INTO cs2.{table} (bookmaker, event_id, slot, kickoff, league, team1, team2,
                                    map_num, market, team, side, line, odds, p_model, p_raw,
                                    edge, rating, backed, code_version, book, book_url)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true,%s,%s,%s)
            ON CONFLICT (bookmaker, event_id, slot) DO UPDATE SET
              kickoff=EXCLUDED.kickoff, market=EXCLUDED.market, team=EXCLUDED.team,
              side=EXCLUDED.side, line=EXCLUDED.line, odds=EXCLUDED.odds,
              p_model=EXCLUDED.p_model, p_raw=EXCLUDED.p_raw, edge=EXCLUDED.edge,
              rating=EXCLUDED.rating, backed=true, code_version=EXCLUDED.code_version,
              book=EXCLUDED.book, book_url=EXCLUDED.book_url, advised_at=now()
            WHERE cs2.{table}.kickoff > now() AND NOT cs2.{table}.placed
              AND cs2.{table}.told_at IS NULL""",  # announced: locked, like placed
                    (bk, ev, slot, kickoff, league, t1, t2, t["map_num"], t["market"],
                     t["team"], t["side"], t["line"], t["odds"], t["p"], t["p_raw"],
                     t["edge"], t["rating"], version, t["book"], t["book_url"]))

    # Advised before, not now: keep the last advice, marked withdrawn - unless
    # Telegram has announced it: the announcement is the bet, sent once and
    # never revised, so the site and the record keep what was sent.
    keep = [f"{bk}|{ev}|{slot}" for bk, ev, slot in best]
    cur.execute(f"""
        UPDATE cs2.{table} SET backed = false, advised_at = now()
         WHERE backed AND kickoff > now() AND NOT placed AND told_at IS NULL
           AND NOT (bookmaker || '|' || event_id || '|' || slot = ANY(%s))""", (keep,))
    return len(by_match), cur.rowcount


def main():
    load_dotenv()
    version = code_version()
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn, conn.cursor() as cur:
        alt, pages = books.betano_lines(conn)
        cur.execute(CANDIDATES, (MARKETS,))
        best, events = {}, {}
        better = 0
        for (bk, ev, kickoff, league, t1, t2, map_num, market, team, side, line, price,
             p_raw, other) in cur.fetchall():
            events[(bk, ev)] = (kickoff, league, t1, t2)
            if not other:
                continue
            q_book = (1 / price) / (1 / price + 1 / other)      # Betano's own pair, margin out
            book, book_url = bk, None
            f = alt.get((ev, market, map_num, team, side, line))
            if f and f[0] > price:
                price, book, book_url = f
                better += 1
            if not (MIN_ODDS <= price <= MAX_ODDS):
                continue
            p = BLEND * p_raw + (1 - BLEND) * q_book
            edge = p * price - 1
            if edge < LEAN_EDGE:
                continue
            k = (bk, ev, f"map{map_num}")
            if k not in best or edge > best[k]["edge"]:
                best[k] = {"map_num": map_num, "market": market, "team": team, "side": side,
                           "line": line, "odds": price, "p": p, "p_raw": p_raw, "edge": edge,
                           "book": book, "book_url": book_url}

        report = [f"Other books priced {len(alt)} Betano lines, higher on {better}"]
        for table in TABLES:
            mine = {k: t for k, t in best.items() if (t["edge"] >= EDGE) == (table == "advice")}
            n_matches, withdrawn = write(cur, table, mine, events, version)
            report.append(f"{len(mine)} {TABLES[table]} on {n_matches} matches, {withdrawn} withdrawn")
            # The other book's match page, for the site's link. Not part of the bet,
            # so it is filled in on tips already announced or placed too.
            for (ev, book), url in pages.items():
                cur.execute(f"""UPDATE cs2.{table} SET book_url = %s
                                  WHERE bookmaker = 'betano' AND event_id = %s AND book = %s
                                    AND kickoff > now() AND book_url IS DISTINCT FROM %s""",
                            (url, ev, book, url))

        # The start time is not part of the bet: a placed tip or one no longer
        # advised still follows the bookmaker's (the Major's matches moved
        # from 10:00 to 05:00-08:00 Prague), so the lock falls at the real start.
        cur.execute("""
            UPDATE cs2.advice a SET kickoff = e.kickoff
              FROM cs2.bk_event e
             WHERE (e.bookmaker, e.event_id) = (a.bookmaker, a.event_id)
               AND a.kickoff > now() AND a.kickoff <> e.kickoff""")
        moved = cur.rowcount
        cur.execute("""
            UPDATE cs2.lean a SET kickoff = e.kickoff
              FROM cs2.bk_event e
             WHERE (e.bookmaker, e.event_id) = (a.bookmaker, a.event_id)
               AND a.kickoff > now() AND a.kickoff <> e.kickoff""")
        moved += cur.rowcount
    print("; ".join(report) + f"; {moved} start times moved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
