// Одноразовий вхід бота в Steam (краще другий акаунт). Зберігає лише refresh-токен.
// Запуск у своєму терміналі:  node ~/all/projects-mini/cs2/demka/steam/login.js
const SteamUser = require('steam-user');
const {load, save, CFG} = require('./common');
// власне читання рядка: показує підказку, пароль — зірочками
const ask = (q, hide) => new Promise(res => {
  process.stdout.write(q);
  let buf = '';
  const raw = process.stdin.isTTY;
  if (raw) process.stdin.setRawMode(true);
  process.stdin.resume();
  const on = chunk => {
    for (const ch of chunk.toString('utf8')) {
      if (ch === '\u0003') { process.stdout.write('\n'); process.exit(130); }
      if (ch === '\r' || ch === '\n') {
        process.stdin.off('data', on);
        if (raw) process.stdin.setRawMode(false);
        process.stdin.pause();
        process.stdout.write('\n');
        return res(buf);
      }
      if (ch === '\u007f' || ch === '\b') {
        if (buf) { buf = [...buf].slice(0, -1).join(''); if (raw) process.stdout.write('\b \b'); }
        continue;
      }
      buf += ch;
      if (raw) process.stdout.write(hide ? '*' : ch);
    }
  };
  process.stdin.on('data', on);
});
(async () => {
  const accountName = (await ask('Логін бота Steam (напр. fish_tim): ')).trim();
  const password = await ask('Пароль (не зберігається): ', true);
  const u = new SteamUser();
  u.on('steamGuard', async (domain, cb, last) => {
    if (last) console.log('Код не підійшов, спробуй ще.');
    cb((await ask(domain ? `Код Steam Guard з пошти ${domain}: ` : 'Код Steam Guard з застосунку (або підтвердь вхід у застосунку й натисни Enter): ')).trim());
  });
  u.on('refreshToken', t => {
    const d = load(); d.bot_account = accountName; d.bot_refresh_token = t; save(d);
    console.log('✓ Токен збережено в', CFG);
  });
  u.on('loggedOn', async () => {
    console.log('✓ Увійшов як', u.steamID.getSteamID64());
    try { await u.requestFreeLicense([730]); } catch {}
    setTimeout(() => { u.logOff(); process.exit(0); }, 2500);
  });
  u.on('error', e => { console.error('✗ Помилка:', e.message); process.exit(1); });
  u.logOn({accountName, password});
})();
