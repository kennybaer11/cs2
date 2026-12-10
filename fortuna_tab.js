// Fortuna (ifortuna.cz) CS2 lines, read in an ifortuna.cz tab. Fortuna's API
// answers a browser but refuses Python requests (403, "Geoblock").
//
// Paste into the console of an open https://www.ifortuna.cz/sazeni/esport-counter-strike
// tab. It lists the CS2 tournaments, then the market list of every pre-match
// fixture starting within 7 days, one request every 2 seconds, and stops on
// the first answer that is not JSON. When window.__ft.state === 'done', save
// the rows:
//
//   copy(JSON.stringify(window.__ft.rows))
//
// into a file and run:  python fortuna_check.py <file>
// Rows: [fixture id, start, tournament, home, away, market type, market, outcome, odd].
// Market types: 02-04 map winner, 02-05 round handicap, 02-06 total rounds,
// 02-eh player kills on a map (outcome "+17.5" over, "-17.5" under).
(async () => {
  const API = 'https://api.ifortuna.cz/offer';
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const getJSON = async u => {
    const r = await fetch(API + u);
    if (!(r.headers.get('content-type') || '').includes('json')) throw new Error('not JSON ' + r.status);
    return r.json();
  };
  const sp = s => (s || '').replace(/ /g, ' ');
  const F = window.__ft = {tours: [], fixtures: [], rows: [], state: 'listing'};
  F.tours = (await getJSON('/structure/api/v1_0/sport/ufo:sprt:02/tournaments?categories=true&timeFilter=all')).tournaments;
  for (const t of F.tours) {
    await sleep(2000);
    const d = await getJSON('/structure/api/v1_0/tournament/' + t.id + '/matches?timeFilter=all');
    for (const f of d.fixtures || d || [])
      if (f.kind === 'PREMATCH' && f.startDatetime - Date.now() < 7 * 24 * 3600e3)
        F.fixtures.push({id: f.id, start: new Date(f.startDatetime).toISOString(), tour: t.name,
          home: sp((f.participants.find(p => p.type === 'HOME') || {}).name),
          away: sp((f.participants.find(p => p.type === 'AWAY') || {}).name)});
  }
  F.state = 'fetching'; F.fetched = 0;
  for (const f of F.fixtures) {
    await sleep(2000);
    const ms = await getJSON('/markets/api/v1_0/fixture/' + f.id + '/markets');
    F.fetched++;
    for (const m of ms) for (const o of m.outcomes || [])
      if (o.odds > 1)
        F.rows.push([f.id, f.start, f.tour, f.home, f.away, m.marketTypeId.replace('ufo:mtyp:', ''),
                     sp(m.name), sp(o.name), o.odds]);
  }
  F.state = 'done';
})().catch(e => { window.__ft.state = 'stopped: ' + e.message; });
