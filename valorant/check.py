"""The Valorant check (first run 29 Nov 2026).

    python valorant/check.py fit       # data/maps.csv: score shape, kappa by walk-forward log-loss
    python valorant/check.py lines K   # Betano's stored Valorant lines (kappa K) v CS2's, same method

The method is the pipeline's: a map's strength from Betano's own map price
(margin out), the score model only shapes the map.
"""
import os
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import model as valmodel  # noqa: E402
from cs2 import model as cs2model  # noqa: E402


# ------------------------------------------------------------------ history

def fit():
    df = pd.read_csv(HERE / "data" / "maps.csv")
    df = df[(df.t1 >= 0) & (df.t2 >= 0)]
    print(len(df), "maps,", df[["ts", "team1", "team2"]].drop_duplicates().shape[0], "matches,",
          pd.to_datetime(df.ts.min(), unit="s").date(), "to", pd.to_datetime(df.ts.max(), unit="s").date())
    sc = Counter(zip(df[["t1", "t2"]].max(axis=1), df[["t1", "t2"]].min(axis=1)))
    odd = {s: n for s, n in sc.items() if (s not in valmodel.INDEX) and ((s[1], s[0]) not in valmodel.INDEX)}
    print("scores outside the Valorant rules:", sorted(odd.items(), key=lambda x: -x[1])[:10])
    df = df[[((a, b) in valmodel.INDEX) for a, b in zip(df.t1, df.t2)]].copy()
    tot = df.t1 + df.t2
    print(f"total rounds: mean {tot.mean():.2f}, sd {tot.std():.2f}; overtime {np.mean(tot > 24):.3f}; "
          f"winner's margin mean {np.mean(abs(df.t1 - df.t2)):.2f}")

    df["match"] = df.ts.astype(str) + df.team1 + df.team2
    df = df.sort_values(["ts", "map_num"])
    test_from = pd.Timestamp("2026-01-01").timestamp()
    base = Counter(zip(df[df.ts < test_from].t1, df[df.ts < test_from].t2))
    tot_b = sum(base.values())
    # baseline: the training period's score frequencies, symmetrised (team order means nothing)
    sym = Counter()
    for (a, b), n in base.items():
        sym[(a, b)] += n / 2
        sym[(b, a)] += n / 2

    results = []
    for k in (0.004, 0.006, 0.01):
        for kappa in (10, 14, 18, 22, 28, 36, 50):
            params = cs2model.Params(k=k, kappa=kappa)
            r = cs2model.Ratings(params)
            ll, llb, win, n = 0.0, 0.0, 0.0, 0
            for _, g in df.groupby("match", sort=False):
                f = g.iloc[0]
                m = r.expected(f.team1, f.team2, None)
                if f.ts >= test_from:
                    d = valmodel.score_dist(m, kappa)
                    for a, b in zip(g.t1, g.t2):
                        ll -= np.log(max(d[valmodel.INDEX[(a, b)]], 1e-9))
                        llb -= np.log(max((sym[(a, b)] + 0.5) / (tot_b + 30), 1e-9))
                        pw = float(d[valmodel.T1 > valmodel.T2].sum())
                        win -= np.log(pw if a > b else 1 - pw)
                        n += 1
                r.update(f.team1, f.team2, None, list(zip(g.t1, g.t2)))
            results.append((k, kappa, ll / n, llb / n, win / n, n))
    res = pd.DataFrame(results, columns=["k", "kappa", "score_ll", "baseline_ll", "winner_ll", "maps"])
    print(res.sort_values("score_ll").to_string(index=False))


# ------------------------------------------------------------------ lines

def _win(dist_fn, m, kappa, T1, T2):
    return float(dist_fn(m, kappa)[T1 > T2].sum())


def m_for_win(q, kappa, game):
    q = min(max(q, 0.03), 0.97)
    return brentq(lambda m: _win(game["dist"], m, kappa, game["T1"], game["T2"]) - q, 0.02, 0.98,
                  xtol=1e-4)


GAMES = {
    "valorant": {"dist": valmodel.score_dist, "T1": valmodel.T1, "T2": valmodel.T2},
    "cs2": {"dist": cs2model.score_dist, "T1": cs2model.T1, "T2": cs2model.T2},
}


def strength(g):
    out = {}
    for n, x in g.groupby("map_num"):
        for market in ("map_winner", "map_result"):
            s = x[x.market == market]
            p = {int(t): 1 / float(pr) for t, pr in zip(s.team, s.price)}
            if 1 in p and 2 in p:
                out[int(n)] = p[1] / (p[1] + p[2])
                break
    return out


def pairs(odds, game, kappa):
    """Every two-way pair Betano prices on a map: margin, its no-vig chance of
    side A, the model's chance of side A."""
    G = GAMES[game]
    T1, T2 = G["T1"], G["T2"]
    tot = T1 + T2
    rows = []
    for ev, g in odds.groupby("event_id"):
        st = strength(g)
        for n, x in g.groupby("map_num"):
            if n not in st:
                continue
            d = G["dist"](m_for_win(st[n], kappa, G), kappa)
            def add(market, pa, pb, model_a, label):
                margin = 1 / pa + 1 / pb - 1
                nv = (1 / pa) / (1 / pa + 1 / pb)
                rows.append({"game": game, "event": ev, "map": n, "market": market, "label": label,
                             "price_a": pa, "price_b": pb, "margin": margin, "novig_a": nv,
                             "model_a": model_a,
                             "ev_a": model_a * pa - 1, "ev_b": (1 - model_a) * pb - 1})
            for (mk, team, line), y in x[x.market.isin(["rounds", "team_rounds"])].groupby(
                    ["market", "team", "line"]):
                s = dict(zip(y.side, y.price))
                if "over" in s and "under" in s:
                    line = float(line)
                    if mk == "rounds":
                        pm = float(d[tot > line].sum())
                    else:
                        pm = float(d[(T1 if int(team) == 1 else T2) > line].sum())
                    add(mk, float(s["over"]), float(s["under"]), pm, f"{mk} t{team} {line}")
            h = x[x.market == "handicap"]
            hp = {(int(t), float(l)): float(p) for t, l, p in zip(h.team, h.line, h.price)}
            for (t, l), p in hp.items():
                if t == 1 and (2, -l) in hp:
                    pm = float(d[(T1 - T2) + l > 0].sum())
                    add("handicap", p, hp[(2, -l)], pm, f"handicap {l:+}")
            o = dict(zip(x[x.market == "overtime"].side, x[x.market == "overtime"].price))
            if "yes" in o and "no" in o:
                add("overtime", float(o["yes"]), float(o["no"]), float(d[tot > 24].sum()), "overtime")
    return pd.DataFrame(rows)


def lines(kappa_val):
    import psycopg
    from dotenv import load_dotenv
    load_dotenv(HERE.parent / ".env")
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        val = pd.read_sql("""SELECT o.* FROM cs2.val_odds o JOIN cs2.val_event e USING (bookmaker, event_id)
                             WHERE o.bookmaker = 'betano' AND e.kickoff > now() - interval '1 day'""", c)
        cs = pd.read_sql("""SELECT o.* FROM cs2.odds o JOIN cs2.bk_event e USING (bookmaker, event_id)
                            WHERE o.bookmaker = 'betano' AND e.kickoff > now() - interval '1 day'""", c)
    for df in (val, cs):
        df["side"] = df.side.fillna("")
        df["line"] = pd.to_numeric(df.line).fillna(0)
        df["team"] = df.team.fillna(0).astype(int)
    p = pd.concat([pairs(val, "valorant", kappa_val), pairs(cs, "cs2", 22.0)])
    p["diff"] = (p.model_a - p.novig_a).abs()
    p["tip"] = (p[["ev_a", "ev_b"]].max(axis=1) >= 0.10) & \
               (((p.ev_a >= 0.10) & p.price_a.between(1.4, 4.5)) | ((p.ev_b >= 0.10) & p.price_b.between(1.4, 4.5)))
    print("matches priced:", p.groupby("game").event.nunique().to_dict())
    summ = p.groupby(["game", "market"]).agg(pairs=("margin", "size"), margin=("margin", "median"),
                                             model_v_betano=("diff", "mean"),
                                             tip_rate=("tip", "mean")).round(3)
    print(summ.to_string())
    print(p.groupby("game").agg(pairs=("margin", "size"), margin=("margin", "median"),
                                model_v_betano=("diff", "mean"), tip_rate=("tip", "mean")).round(3).to_string())
    p.to_csv(HERE / "data" / "pairs.csv", index=False)
    v = p[(p.game == "valorant") & p.tip].sort_values("diff", ascending=False)
    print(v[["event", "map", "label", "price_a", "price_b", "novig_a", "model_a", "ev_a", "ev_b"]].head(15).round(3).to_string())


if __name__ == "__main__":
    {"fit": lambda: fit(), "lines": lambda: lines(float(sys.argv[2]))}[sys.argv[1]]()
