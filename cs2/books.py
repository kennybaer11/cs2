"""Other books' stored CS2 round lines (cs2.esport_odds), set in Betano's terms,
so advice.py can price a Betano line at whichever book pays more.

    fortuna  read every 3 hours by fortuna_local.py; its market types:
             02-06 total rounds on map N, "Více než X" / "Méně než X";
             02-05 round handicap on map N, "1 -2.5" / "2 +2.5" (1, 2: home, away)
    chance   read on request in a browser tab (chance_tab.js), stored by
             tab_load.py: table "Počet kol v N. mapě" (cells "Více než X"),
             "Handicap (kola) ... N. mapa" (cells "<team> -2.5")

All count overtime, as Betano's do. A match is paired with a Betano one by the
two teams' Liquipedia pages (price.team_index), or their names, and a start
within three hours. A price older than FRESH is not used, so a tip is never
made on a price the book may have moved since, nor is one missing from the
match's latest read (the book took that line down).
"""

import re
from datetime import timedelta

BOOKS = ("fortuna", "chance")
FRESH = timedelta(minutes=90)
MAP_N = re.compile(r"(\d)\. map")


def _same(a: tuple, b: tuple) -> bool:
    """Same team: the same Liquipedia page where both have one ("Team Spirit" is not
    "Team Spirit Academy"), else one normalised name inside the other."""
    (pa, na), (pb, nb) = a, b
    if pa and pb:
        return pa == pb
    return na == nb or (min(len(na), len(nb)) >= 4 and (na in nb or nb in na))


def _side(name: str, home: str, away: str):
    """1 or 2: the team a cell starts with ("NAVI Junior -2.5")."""
    n = name.lower()
    hits = [i for i, t in ((1, home), (2, away)) if t and n.startswith(t.lower())]
    return hits[0] if len(hits) == 1 else None


def parse(book: str, mtype: str, market: str, sel: str, home: str, away: str):
    """(market, map_num, team, side, line) in the book's own team order, or None."""
    mm = MAP_N.search(market)
    if not mm:
        return None
    n = int(mm.group(1))
    if book == "fortuna":
        if mtype == "02-06":
            m = re.match(r"(Více|Méně) než ([\d.]+)$", sel)
            return m and ("rounds", n, 0, "over" if m[1] == "Více" else "under", float(m[2]))
        if mtype == "02-05":
            m = re.match(r"([12]) ([+-][\d.]+)$", sel)
            return m and ("handicap", n, int(m[1]), "", float(m[2]))
    if book == "chance":
        if market.startswith("Počet kol v"):
            m = re.match(r"(Více|Méně) než ([\d.]+)$", sel)
            return m and ("rounds", n, 0, "over" if m[1] == "Více" else "under", float(m[2]))
        if market.startswith("Handicap (kola"):
            m = re.match(r"(.*) ([+-][\d.]+)$", sel)
            team = m and _side(m[1], home, away)
            return team and ("handicap", n, team, "", float(m[2]))
    return None


def betano_lines(conn) -> tuple[dict, dict]:
    """{(betano event_id, market, map_num, team, side, line): (best price, book, match page)}
    over the other books, for Betano matches still to start, in Betano's team order;
    and {(betano event_id, book): that book's match page}."""
    from price import norm, team_index
    idx = team_index(conn)
    page = lambda n: (idx.get(norm(n)), norm(n))
    bet = conn.execute("""SELECT event_id, kickoff, team1, team2 FROM cs2.bk_event
                           WHERE bookmaker = 'betano' AND kickoff > now()""").fetchall()
    other = conn.execute("""SELECT bookmaker, event_id, kickoff, team1, team2, url FROM cs2.esport_event
                             WHERE bookmaker = ANY(%s) AND game = 'cs2' AND kickoff > now()""",
                         (list(BOOKS),)).fetchall()
    pair = {}                         # (book, id) -> (betano id, flipped, home, away, url)
    for book, oid, ok, o1, o2, url in other:
        p1, p2 = page(o1), page(o2)
        for bid, bk, b1, b2 in bet:
            if abs((bk - ok).total_seconds()) > 3 * 3600:
                continue
            q1, q2 = page(b1), page(b2)
            if _same(p1, q1) and _same(p2, q2):
                pair[(book, oid)] = (bid, False, o1, o2, url)
            elif _same(p1, q2) and _same(p2, q1):
                pair[(book, oid)] = (bid, True, o1, o2, url)
    pages = {(v[0], book): v[4] for (book, _), v in pair.items() if v[4]}
    if not pair:
        return {}, pages
    rows = conn.execute("""SELECT o.bookmaker, o.event_id, o.mtype, o.market, o.selection, o.price::float
                             FROM cs2.esport_odds o
                             JOIN cs2.esport_event e USING (bookmaker, event_id)
                            WHERE o.bookmaker = ANY(%s) AND o.last_seen > now() - %s
                              AND o.last_seen > e.last_seen - interval '1 minute'""",
                        (list(BOOKS), FRESH)).fetchall()
    out = {}
    for book, oid, mtype, market, sel, price in rows:
        if (book, oid) not in pair:
            continue
        bid, flip, home, away, url = pair[(book, oid)]
        k = parse(book, mtype, market, sel, home, away)
        if not k:
            continue
        market_, n, team, side, line = k
        if team and flip:
            team = 3 - team
        key = (bid, market_, n, team, side, line)
        if key not in out or price > out[key][0]:
            out[key] = (price, book, url)
    return out, pages
