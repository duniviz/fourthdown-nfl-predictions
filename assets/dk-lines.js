/* Shared by Game Center and Prop Desk. Use fetch time for freshness while keeping the book's price-update time. */
window.FDDraftKings = (() => {
  const name = value => String(value || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '')
    .toLowerCase().trim().replace(/(?:[\s.,-]+)(?:jr|junior|sr|senior|ii|iii|iv|v)\.?$/, '').replace(/[^a-z0-9]/g, '');
  const suffix = value => {
    const raw = String(value || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
    const match = raw.match(/(?:[\s.,-]+)(jr|junior|sr|senior|ii|iii|iv|v)\.?$/);
    if (!match) return '';
    return ({junior:'jr',senior:'sr'})[match[1]] || match[1];
  };
  const time = value => typeof value === 'number' ? value : Date.parse(value);
  const aliases = entries => new Map(Object.entries(entries).flatMap(([key, values]) =>
    [key, ...values].map(value => [value.toLowerCase(), key])));
  function create(contract, quotes, now = Date.now(), players = []) {
    const teams = aliases(contract.teams), markets = aliases(contract.markets);
    const playerAliases = new Map(Object.entries(contract.player_aliases || {}).flatMap(([canonical, variants]) =>
      [canonical, ...variants].map(value => [name(value), name(canonical)])));
    const canonicalPlayer = value => playerAliases.get(name(value)) || name(value);
    const team = value => teams.get(String(value || '').toLowerCase());
    const market = value => markets.get(String(value || '').toLowerCase()) || value;
    const identity = (p, m, a, b, k) => {
      const pair = [team(a), team(b)];
      if (!name(p) || !m || !pair.every(Boolean) || pair[0] === pair[1] || !Number.isFinite(k)) return null;
      return [canonicalPlayer(p), market(m), ...pair.sort(), k].join('|');
    };
    const rows = new Map();
    for (const q of quotes) {
      const kick = time(q.commence_time), providerStamp = time(q.last_update);
      const stamp = time(q.observed_at_utc || q.last_update);
      const key = identity(q.player, q.market_key, q.away_team, q.home_team, kick);
      if (!key || (q.bookmaker && q.bookmaker !== 'draftkings') || !Number.isFinite(stamp) ||
          stamp >= kick || stamp > now || !Number.isFinite(providerStamp) || providerStamp >= kick || providerStamp > now ||
          typeof q.line === 'boolean' || !(Number(q.line) > 0) || !Number.isFinite(Number(q.line))) continue;
      const rowKey = key + '|' + suffix(q.player);
      const old = rows.get(rowKey);
      if (!old || old.last_update < stamp) rows.set(rowKey, {...q, line:Number(q.line), last_update:stamp, provider_last_update:providerStamp});
      else if (old.last_update === stamp && old.line !== Number(q.line)) old.ambiguous = true;
    }
    // Index once: each lookup previously scanned every quote and every roster row.
    const quotesByBase = new Map();
    for (const [key, quote] of rows) {
      const base = key.slice(0, key.lastIndexOf('|'));
      if (!quotesByBase.has(base)) quotesByBase.set(base, []);
      quotesByBase.get(base).push(quote);
    }
    const rosterByIdentity = new Map();
    for (const r of Array.isArray(players) ? players : []) {
      const id = identity(r.player || r.player_name, r.market_key || r.stat_key || r.market, r.team, r.opponent, 0);
      if (!id) continue;
      if (!rosterByIdentity.has(id)) rosterByIdentity.set(id, []);
      rosterByIdentity.get(id).push(r);
    }
    const find = (p, kickoff) => {
      const base = identity(p.player, p.market_key || p.stat_key || p.market, p.team, p.opponent, time(kickoff));
      if (!base) return null;
      const requestedSuffix = suffix(p.player);
      let candidates = (quotesByBase.get(base) || []).filter(q => !q.ambiguous && (!requestedSuffix || !suffix(q.player) || suffix(q.player) === requestedSuffix));
      if (p.player_id != null) {
        const exactIds = candidates.filter(q => q.player_id != null && String(q.player_id) === String(p.player_id));
        // Provider IDs may use a different namespace than the projection feed.
        // Prefer an exact ID match, but retain the strict name/team/market/game
        // match when no provider ID agrees.
        if (exactIds.length) candidates = exactIds;
      }
      if (candidates.length !== 1) return null;
      const quote = candidates[0];
      if (requestedSuffix && suffix(quote.player) && requestedSuffix !== suffix(quote.player)) return null;
      const rosterId = identity(p.player, p.market_key || p.stat_key || p.market, p.team, p.opponent, 0);
      const allRoster = rosterByIdentity.get(rosterId) || [];
      const uniqueRoster = new Map();
      for (const r of allRoster) {
        const rosterName = r.player || r.player_name;
        const key = [canonicalPlayer(rosterName), suffix(rosterName), team(r.team), team(r.opponent),
          market(r.market_key || r.stat_key || r.market), String(r.player_id || '')].join('|');
        if (!uniqueRoster.has(key)) uniqueRoster.set(key, r);
      }
      let roster = [...uniqueRoster.values()];
      const quoteSuffix = suffix(quote.player);
      if (requestedSuffix && quoteSuffix && requestedSuffix !== quoteSuffix) return null;
      // Resolve a shared name by suffix before considering projection-feed IDs.
      // Provider IDs can be from a different namespace and must not hide a
      // second roster entry with the same normalized name.
      if (roster.length > 1) {
        const exact = roster.filter(r =>
          quoteSuffix && suffix(r.player || r.player_name) === quoteSuffix);
        if (exact.length !== 1) return null;
        roster = exact;
      }
      if (roster.length === 1) {
        const rosterSuffix = suffix(roster[0].player || roster[0].player_name);
        if (quoteSuffix && rosterSuffix && quoteSuffix !== rosterSuffix) return null;
      }
      return quote;
    };
    return {find, market, team, rows:[...rows.values()].filter(q => !q.ambiguous)};
  }
  // Legacy read-only panels use the same quote matcher and a verified current
  // slate. Desk research rows may omit game_id: both teams and the feed's
  // season/week must resolve one exact current matchup, never a name alone.
  function createSlate(contract, odds, slate, feeds, now = Date.now()) {
    const accepted = Array.isArray(odds?.rows) && odds.bookmaker === 'draftkings' ? odds.rows : [];
    const empty = create(contract, [], now);
    const fresh = value => Number.isFinite(time(value)) && time(value)<=now && now-time(value)<=36*3600000;
    const slateValid = fresh(slate?.generated_at_utc) && Number.isInteger(slate?.season) && Number.isInteger(slate?.week);
    const sameSlate = feed => slateValid && feed?.season===slate.season && feed?.week===slate.week && fresh(feed.generated_at_utc);
    const games = slateValid ? (slate.games||[]).filter(g=>g.game_id && Number.isFinite(time(g.kickoff_utc)) && time(g.kickoff_utc)>now &&
      empty.team(g.home) && empty.team(g.away) && empty.team(g.home)!==empty.team(g.away)) : [];
    function context(row, feed) {
      if (!sameSlate(feed) || !row?.player_id || !empty.team(row.team) || !empty.team(row.opponent)) return null;
      const player = row.player || row.player_name;
      const market = empty.market(row.market_key || row.stat_key || row.market);
      const matches = games.filter(g=> (!row.game_id || String(row.game_id)===String(g.game_id)) &&
        ((empty.team(row.team)===empty.team(g.home)&&empty.team(row.opponent)===empty.team(g.away)) ||
         (empty.team(row.team)===empty.team(g.away)&&empty.team(row.opponent)===empty.team(g.home))) &&
        (!row.kickoff_utc || time(row.kickoff_utc)===time(g.kickoff_utc)) &&
        time(feed.generated_at_utc)<time(g.kickoff_utc));
      if (!player || !market || matches.length!==1) return null;
      return {row:{...row,player,market_key:market,game_id:matches[0].game_id},game:matches[0]};
    }
    const roster = [];
    for (const feed of feeds||[]) {
      for (const row of feed?.players || feed?.comparisons || []) {
        const c=context(row,feed);
        if(c) roster.push(c.row);
      }
    }
    const rosterAvailable = sameSlate(feeds?.[0]) && Array.isArray(feeds[0].players) && feeds[0].players.length>0;
    const index=create(contract,rosterAvailable&&fresh(odds?.generated_at_utc)?accepted:[],now,roster);
    function find(row,feed) {
      const c=context(row,feed);
      if (!c) return null;
      const quote=index.find(c.row,c.game.kickoff_utc);
      return {...c,quote:quote && now-quote.last_update<=36*3600000 ? quote : null};
    }
    // The season-stat modal receives a name-only UI click. Only resolve an
    // upcoming quote when its verified ESPN athlete ID joins to one GSIS ID,
    // one game and one same-market current forecast. A history name alone is
    // never sufficient to attach a future quote.
    function findAthlete(athleteId, market, modelFeeds) {
      if (!athleteId || !/^\d+$/.test(String(athleteId))) return null;
      const owners=roster.filter(r=>String(r.espn_athlete_id||'')===String(athleteId));
      const ids=new Set(owners.map(r=>[r.player_id,r.game_id,r.team,r.opponent].join('|')));
      if(ids.size!==1) return null;
      const owner=owners[0];
      for(const feed of modelFeeds||[]) {
        const rows=(feed?.players||feed?.comparisons||[]).filter(r=>String(r.player_id)===String(owner.player_id) &&
          empty.market(r.market_key||r.stat_key||r.market)===market);
        const matches=rows.map(r=>find(r,feed)).filter(c=>c && c.row.game_id===owner.game_id &&
          empty.team(c.row.team)===empty.team(owner.team) && empty.team(c.row.opponent)===empty.team(owner.opponent));
        if(matches.length>1)return null;
        if(matches.length===1)return matches[0];
      }
      return null;
    }
    return {context,find,findAthlete};
  }
  const ready = fetch('assets/dk-markets.json',{cache:'no-store'}).then(r => {
    if (!r.ok) throw Error('DraftKings market definitions unavailable');
    return r.json();
  });
  return {name, create, createSlate, ready};
})();
