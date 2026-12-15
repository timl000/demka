// Спільне: конфіг ~/.config/demka.json (там коди і токен бота, ніколи не в репо)
const fs = require('fs'), os = require('os'), path = require('path');
const CFG = process.env.DEMKA_CONFIG || path.join(os.homedir(), '.config/demka.json');
function load() { try { return JSON.parse(fs.readFileSync(CFG, 'utf8')); } catch { return {}; } }
function save(d) { fs.writeFileSync(CFG, JSON.stringify(d, null, 1), {mode: 0o600}); }
module.exports = {CFG, load, save};
