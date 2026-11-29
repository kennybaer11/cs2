"""Valorant map scores from Liquipedia's rendered event pages -> data/maps.csv.

    python valorant/collect.py      # S- and A-tier from 2025; pages are cached for good

Valorant event pages fill their {{Match}} entries from Liquipedia's database,
so the scores are only in the rendered HTML (each match's popup). One parse
call a page, 30 s apart, as the API terms ask.
"""
import csv
import html as H
import re
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from lpv import lp  # noqa: E402

SKIP = re.compile(r"/(Statistics|Additional Content|Media|Broadcast|Results|Map Pool|Ranking"
                  r"|Notable|Transfers|Rosters|Discussion|Qualification)$", re.I)


def tier_events(tier: str, keep) -> list[str]:
    html = lp._call({"action": "parse", "page": f"{tier}-Tier_Tournaments", "prop": "text"},
                    cache_key=f"vlist|{tier}")["parse"]["text"]
    ts = re.findall(r'class="column&#95;&#95;tournament"[^>]*>\s*<a href="/valorant/([^"]+)"', html)
    out = []
    for t in ts:
        t = lp.requests.utils.unquote(t).replace("_", " ")
        if keep(t) and t not in out:
            out.append(t)
    return out


def year_of(t: str) -> int:
    m = re.search(r"(20\d\d)", t)
    return int(m[1]) if m else 0


def popups(page: str, html: str) -> list[dict]:
    out = []
    for chunk in html.split('brkts-match-info-popup')[1:]:
        chunk = chunk.split('brkts-popup-footer')[0]
        ts = re.search(r'data-timestamp="(\d+)"', chunk)
        heads = re.findall(r'match-info-header-opponent[^"]*"><div class="block-team[^"]*">.*?title="([^"]+)"',
                           chunk, re.S)
        if len(heads) < 2:
            continue
        rows = chunk.split('brkts-popup-body-grid-row"')[1:]
        maps = []
        for n, r in enumerate(rows, 1):
            sc = re.findall(r'brkts-popup-body-detailed-scores-main-score">([^<]*)<', r)
            mp = re.search(r'brkts-popup-spaced">(?:<s>)?<a href="/valorant/[^"]+" title="([^"]+)"', r)
            if len(sc) >= 2 and sc[0].strip().isdigit() and sc[1].strip().isdigit():
                maps.append((n, mp[1] if mp else "", int(sc[0]), int(sc[1])))
        if maps:
            out.append({"page": page, "ts": int(ts[1]) if ts else 0,
                        "team1": H.unescape(heads[0]), "team2": H.unescape(heads[1]), "maps": maps})
    return out


def main():
    events = tier_events("S", lambda t: year_of(t) >= 2025) + \
             tier_events("A", lambda t: year_of(t) >= 2025)
    pages = []
    for e in events:
        pages.append(e)
        pages += [s for s in lp.subpages(e) if not SKIP.search(s)]
    print(len(events), "events,", len(pages), "pages", flush=True)
    seen, rows = set(), []
    for i, p in enumerate(pages, 1):
        try:                                           # one-off: cache every page
            html = lp._call({"action": "parse", "page": p, "prop": "text"},
                            cache_key="vpage|" + p)["parse"]["text"]
        except Exception as ex:                        # a missing page, say
            print("  !!", p, ex, flush=True)
            continue
        n = 0
        for m in popups(p, html):
            key = (m["ts"], m["team1"], m["team2"])
            if key in seen:
                continue
            seen.add(key)
            for num, name, a, b in m["maps"]:
                rows.append([m["ts"], p, m["team1"], m["team2"], num, name, a, b]); n += 1
        print(f"{i}/{len(pages)} {p}: {n} maps", flush=True)
    with open(HERE / "data" / "maps.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ts", "page", "team1", "team2", "map_num", "map", "t1", "t2"])
        w.writerows(sorted(rows))
    print("maps:", len(rows))


if __name__ == "__main__":
    main()
