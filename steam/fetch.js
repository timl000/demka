// Нові матчі: ланцюжок кодів через Steam Web API → посилання на демки від координатора CS2.
// Вивід: JSON-масив [{code, matchid, time, url}] у stdout. Нові коди дописує в конфіг.
const SteamUser = require('steam-user');
const GlobalOffensive = require('globaloffensive');
const {load, save} = require('./common');

async function nextCodes(cfg) {
  const out = [];
  let code = cfg.last_code;
  for (let i = 0; i < 50; i++) {
    const url = `https://api.steampowered.com/ICSGOPlayers_730/GetNextMatchSharingCode/v1?key=${cfg.api_key}&steamid=${cfg.steamid}&steamidkey=${cfg.auth_code}&knowncode=${code}`;
    const r = await fetch(url);
    if (r.status !== 200) break;           // 202 + n/a — новіших нема
    const n = (await r.json()).result.nextcode;
    if (!n || n === 'n/a') break;
    out.push(n); code = n;
  }
  return out;
}

(async () => {
  const cfg = load();
  const fresh = await nextCodes(cfg);
  // що треба ще отримати: нові + ті, що раніше не вдалося (pending) + явно передані аргументами
  const want = [...new Set([...(cfg.pending || []), ...fresh, ...process.argv.slice(2)])];
  if (fresh.length) cfg.last_code = fresh[fresh.length - 1];
  if (!want.length) { save(cfg); console.log('[]'); process.exit(0); }
  if (!cfg.bot_refresh_token) { cfg.pending = want; save(cfg); console.error('нема токена бота — запусти login.js'); process.exit(2); }

  const u = new SteamUser();
  const cs = new GlobalOffensive(u);
  const res = [], left = new Set(want);
  const done = () => {
    cfg.pending = [...left]; save(cfg);
    console.log(JSON.stringify(res)); u.logOff(); setTimeout(() => process.exit(0), 300);
  };
  setTimeout(() => { console.error('таймаут, лишилось', left.size); done(); }, 90000);
  u.on('refreshToken', t => { cfg.bot_refresh_token = t; });
  u.on('error', e => { console.error('steam:', e.message); cfg.pending = want; save(cfg); process.exit(1); });
  u.on('loggedOn', () => u.gamesPlayed([730]));
  cs.on('connectedToGC', async () => {
    for (const code of want) {
      const m = await new Promise(resolve => {
        const t = setTimeout(() => resolve(null), 15000);
        cs.once('matchList', list => { clearTimeout(t); resolve(list && list[0]); });
        cs.requestGame(code);
      });
      if (!m) { console.error('нема відповіді для', code); continue; }
      const rs = m.roundstatsall || [];
      const url = [...rs].reverse().find(r => r.map)?.map || null;
      res.push({code, matchid: String(m.matchid), time: m.matchtime, url});
      if (url) left.delete(code);
    }
    done();
  });
  u.logOn({refreshToken: cfg.bot_refresh_token});
})();
