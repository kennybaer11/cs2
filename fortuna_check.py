"""Price Fortuna CS2 lines with the map-shape model and set them beside Betano.

    python fortuna_check.py fortuna.json

fortuna.json: the rows an ifortuna.cz tab collects (see fortuna_tab.js):
[fixture id, start, tournament, home, away, market type, market, outcome, odd].

Shows, per market, Fortuna's margin; then prices round handicaps and total
rounds with the model, the map strength taken (margin out) from Fortuna's own
map-winner price and from Betano's stored one, as chance_check.py does for
Chance; then the same lines at Betano where Betano has them, and what taking
the better of the two prices would be worth. Player-kill lines get margins
only: the model has nothing to price them with. Nothing is stored or advised.
"""

import os
import re
import sys
import warnings

import pandas as pd
import psycopg
from dotenv import load_dotenv

from chance_check import betano_strength, load_rows
from cs2 import model
from price import m_for_win, norm

warnings.filterwarnings("ignore")
KAPPA = model.Params().kappa
MAP_N = re.compile(r"(\d)\. map")
KIND = {"02-04": "map_winner", "02-05": "handicap", "02-06": "rounds", "02-eh": "kills"}


def tidy(rows):
    """One row per outcome: kind, map, team (handicap/winner), side, line."""
    d = pd.DataFrame(rows, columns=["id", "start", "tour", "home", "away", "type", "market", "outcome", "odd"])
    d["kind"] = d["type"].map(KIND)
    d = d[d.kind.notna()].copy()
    d["map"] = d.market.str.extract(MAP_N)[0].astype(float)
    team, side, line = [], [], []
    for r in d.itertuples():
        t, s, ln = 0, "", None
        if r.kind == "rounds":
            m = re.match(r"(Více|Méně) než ([\d.]+)", r.outcome)
            if m:
                s, ln = ("over" if m[1] == "Více" else "under"), float(m[2])
        elif r.kind == "handicap":
            m = re.match(r"([12]) ([+-][\d.]+)$", r.outcome)
            if m:
                t, ln = int(m[1]), float(m[2])
        elif r.kind == "kills":
            m = re.match(r"([+-])([\d.]+)$", r.outcome)
            if m:
                s, ln = ("over" if m[1] == "+" else "under"), float(m[2])
        else:
            t = 1 if r.outcome == r.home else 2 if r.outcome == r.away else 0
        team.append(t); side.append(s); line.append(ln)
    d["team"], d["side"], d["line"] = team, side, line
    return d


def pairs(d):
    """Two-way pairs: (id, kind, map, market, |line|) -> price of side a / side b, with
    a = over, team 1 (handicap: team 1 at +line), b = the other side."""
    out = []
    for (fid, kind, n, mk), g in d.groupby(["id", "kind", "map", "market"]):
        if kind in ("rounds", "kills"):
            for ln, h in g.groupby("line"):
                p = dict(zip(h.side, h.odd))
                if "over" in p and "under" in p:
                    out.append((fid, kind, n, mk, ln, p["over"], p["under"]))
        elif kind == "handicap":
            p = {(t, ln): o for t, ln, o in zip(g.team, g.line, g.odd)}
            for (t, ln), o in p.items():
                if t == 1 and (2, -ln) in p:
                    out.append((fid, kind, n, mk, ln, o, p[(2, -ln)]))
        else:
            p = dict(zip(g.team, g.odd))
            if 1 in p and 2 in p:
                out.append((fid, kind, n, mk, 0.0, p[1], p[2]))
    return pd.DataFrame(out, columns=["id", "kind", "map", "market", "line", "a", "b"])


def model_a(dist, kind, line):
    """Model chance of side a (over, or team 1 with the handicap line)."""
    if kind == "rounds":
        return model.prob_total_over(dist, line)
    return model.prob_handicap(dist, 1, line)


def betano_lines(conn):
    """Betano's stored round lines for matches still to start, as pairs like pairs()."""
    q = conn.execute("""
        SELECT e.team1, e.team2, o.market, o.map_num, o.team, o.side, o.line::float, o.price::float
          FROM cs2.odds o JOIN cs2.bk_event e USING (bookmaker, event_id)
         WHERE e.kickoff > now() - interval '3 hours' AND o.market IN ('rounds', 'handicap')""").fetchall()
    b = {}
    for t1, t2, mk, n, team, side, line, price in q:
        key = (norm(t1), norm(t2), mk, n)
        if mk == "rounds":
            b.setdefault(key + (line,), {})["a" if side == "over" else "b"] = price
        else:
            ln = line if team == 1 else -line
            b.setdefault(key + (ln,), {})["a" if team == 1 else "b"] = price
    return {k: v for k, v in b.items() if "a" in v and "b" in v}


def main():
    load_dotenv()
    d = tidy(load_rows(sys.argv[1]))
    names = d.groupby("id")[["start", "tour", "home", "away"]].first()
    p = pairs(d)
    p["margin"] = 1 / p.a + 1 / p.b - 1
    pd.set_option("display.width", 220)
    print(f"{d.id.nunique()} Fortuna fixtures; with round lines: {p[p.kind.isin(['rounds', 'handicap'])].id.nunique()}, "
          f"with player kills: {p[p.kind == 'kills'].id.nunique()}")
    print("\nmedian margin per market (pairs):")
    print(p.groupby("kind").margin.agg(["median", "count"]).round(3).to_string())

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        bet, blines = betano_strength(conn), betano_lines(conn)
    same = lambda x, y: x == y or (min(len(x), len(y)) >= 3 and (x in y or y in x))

    def betano_key(fid):
        """Betano's (home, away) normalised names for a Fortuna fixture, and whether flipped."""
        h, a = norm(names.home[fid]), norm(names.away[fid])
        for (bh, ba, _) in bet:
            if same(bh, h) and same(ba, a):
                return (bh, ba), False
            if same(bh, a) and same(ba, h):
                return (bh, ba), True
        return None, False

    out = []
    for (fid, n), g in p[p.kind.isin(["rounds", "handicap"])].groupby(["id", "map"]):
        n = int(n)
        w = p[(p.id == fid) & (p["map"] == n) & (p.kind == "map_winner")]
        strengths = {}
        if len(w):
            strengths["fortuna"] = (1 / w.a.iloc[0]) / (1 / w.a.iloc[0] + 1 / w.b.iloc[0])
        bk, flip = betano_key(fid)
        if bk and (bk + (n,)) in bet:
            q = bet[bk + (n,)]
            strengths["betano"] = 1 - q if flip else q
        dists = {s: model.score_dist(m_for_win(q, KAPPA), KAPPA) for s, q in strengths.items()}
        for r in g.itertuples():
            row = {"start": names.start[fid][5:16].replace("T", " "), "match": f"{names.home[fid]} v {names.away[fid]}",
                   "map": n, "kind": r.kind, "line": r.line, "a": r.a, "b": r.b}
            for s, dist in dists.items():
                pa = model_a(dist, r.kind, r.line)
                row[f"edge_{s}"] = max(pa * r.a, (1 - pa) * r.b) - 1
                row[f"pick_{s}"] = "a" if pa * r.a >= (1 - pa) * r.b else "b"
            if bk:
                ln = -r.line if (flip and r.kind == "handicap") else r.line
                x = blines.get(bk + (r.kind, n, ln))
                if x:
                    ba, bb = (x["b"], x["a"]) if (flip and r.kind == "handicap") else (x["a"], x["b"])
                    row["bt_a"], row["bt_b"] = ba, bb
            out.append(row)
    e = pd.DataFrame(out)
    for s in ("fortuna", "betano"):
        c = f"edge_{s}"
        if c in e:
            s_ = e.dropna(subset=[c])
            print(f"\n== model, strength from {s}: {s_.match.nunique()} matches, {len(s_)} lines; "
                  f"best side edge >= 10%: {(s_[c] >= .10).sum()}, >= 5%: {(s_[c] >= .05).sum()}")
            print(s_.sort_values(c, ascending=False).head(10)
                  [["start", "match", "map", "kind", "line", "a", "b", c, f"pick_{s}"]].round(3).to_string(index=False))
    if "bt_a" in e:
        m = e.dropna(subset=["bt_a"]).copy()
        nv = lambda a, b: (1 / a) / (1 / a + 1 / b)
        m["gap"] = nv(m.a, m.b) - nv(m.bt_a, m.bt_b)
        fair = (nv(m.a, m.b) + nv(m.bt_a, m.bt_b)) / 2
        m["best_value"] = pd.concat([fair * m[["a", "bt_a"]].max(axis=1), (1 - fair) * m[["b", "bt_b"]].max(axis=1)], axis=1).max(axis=1) - 1
        m["best_margin"] = 1 / m[["a", "bt_a"]].max(axis=1) + 1 / m[["b", "bt_b"]].max(axis=1) - 1
        print(f"\n== Fortuna v Betano, same lines: {len(m)} in {m.match.nunique()} matches; "
              f"mean |no-vig gap| {m.gap.abs().mean():.3f}, max {m.gap.abs().max():.3f}; "
              f"median margin taking the better price {m.best_margin.median():.3f}; "
              f"better price worth >= 3%: {(m.best_value >= .03).sum()}, >= 5%: {(m.best_value >= .05).sum()}")
        print(m.sort_values("best_value", ascending=False).head(8)
              [["match", "map", "kind", "line", "a", "b", "bt_a", "bt_b", "gap", "best_value"]].round(3).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
