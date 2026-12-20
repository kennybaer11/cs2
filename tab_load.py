"""Store a bookmaker's CS2 lines read in a browser tab, then re-run the advice.

    python tab_load.py chance rows.json     # rows from chance_tab.js

Chance refuses scripts, so its lines are read on request from an open
chance.cz tab (chance_tab.js, one request every 2 seconds) and saved as JSON:
[match id, start, competition, home, away, table, box, cell, odd] per price.
They go to cs2.esport_event/esport_odds unparsed (bookmaker 'chance'), like
Fortuna's; cs2/books.py reads them into Betano's lines, and advice.py prices
each line at whichever book pays more. A price counts for 90 minutes, so this
runs advice.py at once; notify.py sends any new tip on its next run.
"""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent


def chance(rows):
    """{match id: (event, [price rows])} from chance_tab.js rows."""
    out = {}
    for mid, start, comp, home, away, table, box, cell, odd in rows:
        e, prices = out.setdefault(str(mid), ({
            "event_id": str(mid), "kickoff": datetime.fromisoformat(start.replace("Z", "+00:00")),
            "league": comp, "team1": home, "team2": away,
            "url": f"https://www.chance.cz/kurzy/zapas/esporty/{mid}"}, []))
        prices.append({"mtype": box or "", "market": table, "selection": cell, "line": 0,
                       "price": float(odd)})
    return out


READERS = {"chance": chance}


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in READERS:
        sys.exit(f"usage: python tab_load.py {{{','.join(READERS)}}} rows.json")
    book, path = sys.argv[1], sys.argv[2]
    load_dotenv(HERE / ".env")
    from chance_check import load_rows
    from cs2 import db
    matches = READERS[book](load_rows(path))
    conn = db.connect()
    n = 0
    for e, prices in matches.values():
        # One price per cell: a cell listed twice keeps its last odds.
        uniq = {(p["mtype"], p["market"], p["selection"]): p for p in prices}
        db.save_raw(conn, book, e, list(uniq.values()), game="cs2")
        n += len(uniq)
    conn.close()
    print(f"{book}: {len(matches)} matches, {n} prices stored")
    subprocess.run([sys.executable, str(HERE / "advice.py")], cwd=HERE, check=False)


if __name__ == "__main__":
    main()
