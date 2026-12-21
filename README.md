# cs2 — pricing Counter-Strike 2 round lines

The e-sports counterpart to posession (football possession) and aces (tennis
aces): estimate the score distribution of every map, turn it into a
probability for any round line, and compare that with the bookmakers' prices.

Separate from posession, but shares its Neon database through its own `cs2`
schema, so `DATABASE_URL` is the same string.

## Markets

Betano (`cs2/betano.py`) and Chance.cz price, per map **number** (the veto
comes just before play, so the map itself is unknown):

- total rounds, over/under a ladder of lines
- round handicap per team
- one team's rounds, over/under
- overtime yes/no, exact map score

All of them follow from one distribution of the map's final score.

**Best price.** Each Betano line is priced at whichever book pays more:
Betano, Fortuna or Chance (`cs2/books.py`, the same line at another book read
in the last 90 minutes). The model's chance stays the same; only the odds, and
the book the tip names (`book` in cs2.advice / cs2.lean), change.

Chance and Fortuna refuse scripts. Chance is read on request from an open tab
(`chance_tab.js`, pasted into the console), saved as JSON and stored with
`python tab_load.py chance rows.json`, which re-runs advice.py; notify.py sends
any new tip on its next run. Sazka (Allwyn) has no round lines on CS2
(checked 20 Dec 2026: match and map winners, maps ±1.5 and over/under 2.5
only), so it has no reader.
Fortuna is read every 3 hours by `fortuna_local.py` (scheduled task "cs2
Fortuna", via `fortuna_local.ps1`): a background Chrome on the PC opens its CS2
page and reads the API from inside it, one request every 2 seconds, stopping on
any refusal. Every Fortuna market is stored unparsed in `cs2.esport_odds`
(bookmaker `fortuna`). Fortuna has round handicaps, totals on map 1 only, and
player kills on map 1; no team rounds, overtime or exact score.

## Data

Liquipedia's Counter-Strike wiki through its MediaWiki API
(`cs2/liquipedia.py`): every S-, A- and B-tier CS2 event from 2024, each map
with both teams' rounds per half and per overtime. HLTV refuses scripts (403).

Liquipedia's API terms: an identifying User-Agent, gzip, one request every
2 seconds, one `action=parse` every 30 seconds. Its content is **CC-BY-SA 3.0**:
anything published from it credits Liquipedia.

```bash
python collect.py           # about an hour the first time; later only events still on
python teams.py             # resolve team template keys to team pages
python odds.py              # store Betano's round lines for matches still to start
```

## The model

`cs2/model.py`:

1. **Ratings.** Team 1's expected share of rounds is logistic(R1 - R2). After
   each match the ratings move along the gradient of a binomial likelihood on
   the rounds won (online logistic regression). New teams start at their
   tournament tier's prior.
2. **One map.** The chance of winning a round on the day is spread around that
   share as a Beta distribution (map, form, momentum); given it, the CS2 rules
   (first to 13, overtime blocks of six, first to 4) give every final score
   exactly.

```bash
python backtest.py --start 2025-01-01      # walk-forward, against a no-information baseline
python tune.py                             # grid over k and kappa: fit on 2025, check on 2026
```

Tuned 7 Nov 2026: k = 0.006, kappa = 22. On 2026 maps the score log-loss is
2.977 against about 3.05 for the baseline, and the map winner 0.656 against 0.693.

## Prices and settlement

```bash
python price.py --store     # the model's probability and edge on every stored line -> cs2.priced
python settle.py            # pair played matches with Liquipedia results, settle the lines
```

A line keeps its last price before kick-off. A line on a map that was not
played is void. betken.cz's E-sport pages read cs2.priced: the public page says
no tips are given yet; the admin page shows every line and the scoreboard -
the model's log-loss against Betano's own probability with its margin taken
out, and flat-stake results on lines the model rated +10% or better.

```bash
python compare.py           # settled lines: own team ratings v Betano's map price as the strength
```

Since 11 Nov 2026 a map's strength comes from Betano's map price and the model
only shapes the score. `compare.py` checks that choice on every settled line;
on 20 Nov (42 matches) the own ratings lost at every blend weight.

## Tips

```bash
python advice.py            # after price.py --store: cs2.advice, the tips on betken.cz/esport
```

The model's chance on the line (strength from Betano's map price, the shape
from the model), +1% value or more, odds 1.40-4.50, a price on both
sides of the line, at most one tip per map, quarter-Kelly stakes shared per
match. A tip is rewritten until its match starts and locked by the database
from then on; settle.py settles the tips with the lines.

Until 20 Dec 2026 the chance was blended 3:1 with Betano's and the bar was
+10%: 2 tips in five weeks. Replayed on 40,658 sides settled since 12 Nov,
the model's chance alone with a +5% bar gave 10 tips (+40% flat, a small
sample); adding our own team ratings to the strength lost at every weight.
From 21 Dec 2026 the bar is +1%: on 42,776 sides settled to 20 Dec the model's
chance matched the results at every odds level (e.g. 24.0% against 23.5% won
at odds 3.0-4.5), and one tip per map at +1% gave 44 tips, ~8 a week, at +14%
flat (+28% for the 11 at +5%, but a 29% chance of a loss against 25%).

**Leans** (`cs2.lean`, from 16 Dec 2026): a map whose best line has 0% to
+1% value (+1% to +5% until 21 Dec) gets a lean instead, by the same rules, stored and settled like a
tip but not announced on Telegram. They are a trial: the +10% bar gave 2 tips
in five weeks, and on the lines since 12 Nov a +1% bar gave 35 settled bets at
+16% flat, too few to tell from luck. Their own table keeps them out of the tip
record and the site's tip page; drop them if ~150-200 settled show no edge.

## On the server

`deploy/run_cs2.sh` in the posession repo runs every three hours on the
posession server: collect, teams, settle, price, advice, notify.

**Betano refuses the server** (HTTP 403 on every request, tennis too, since at
least 6 Nov 2026), so its lines are fetched from the owner's PC, like the
tennis Betano lines. This fetches the lines, prices them, writes the tips and
tells Telegram:

```powershell
powershell -ExecutionPolicy Bypass -File C:\Users\kenny\cs2\betano_local.ps1
```

## Valorant: lines stored, nothing priced

A one-off check (29 Nov 2026, `valorant/`) asked whether Betano prices
Valorant's round lines more loosely than CS2's. It does not seem to: the same
market codes, the score shape that fits its totals and handicaps is the same
as CS2's (kappa 18-20), and the margin is a little higher (8.1% v 7.2% per
two-way line). Overtime is overpriced in both games (Betano ~16%, history
10-11%), but backing "no overtime" at ~1.11 only breaks even.

Fitted on Liquipedia history alone, Valorant's kappa comes out near 10, which
would flag many unders. That is probably the own ratings being weak (map
winner log-loss 0.683 v 0.693 for a coin), not the shape, and only settled
lines can say. So `betano_local.ps1` now also stores Valorant's lines, after
CS2's, in `cs2.val_event` / `cs2.val_odds`; nothing prices, tips or settles
them yet.

```bash
python odds.py --game valorant      # store Betano's Valorant lines
python valorant/collect.py          # Liquipedia map scores -> valorant/data/maps.csv
python valorant/check.py fit        # Valorant score shape, kappa by walk-forward log-loss
python valorant/check.py lines 18   # stored Valorant lines v CS2's, same method
```

Liquipedia's Valorant pages fill their matches from its database, so the
scores are only in the rendered page (one parse call per page, 30 s apart).
