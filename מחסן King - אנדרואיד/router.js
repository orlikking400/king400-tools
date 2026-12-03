'use strict';
/* במקום שרת: אותם "api" כמו בגרסת המחשב, מקומית בטלפון. קבצים דרך הגשר King (Java). */
const INTERNAL = 'internal:KingBackup-מחסן.kpv';
const S = { path: localStorage.getItem('kingPath') || '', name: localStorage.getItem('kingName') || '', rows: null, key: null, salt: null, lastUse: 0, fails: 0 };
const cbs = {};
let cbN = 0;
window.__kingCb = (id, json) => { const f = cbs[id]; delete cbs[id]; if (f) f(json ? JSON.parse(json) : null); };
function bridgeCall(fn, ...args) { return new Promise((res) => { const id = String(++cbN); cbs[id] = res; King[fn](id, ...args); }); }
function recent() { try { return JSON.parse(localStorage.getItem('kingRecent') || '[]'); } catch { return []; } }
function addRecent(path, name) { const r = recent().filter((x) => x.path !== path); r.unshift({ path, name, mtime: Math.floor(Date.now() / 1000) }); localStorage.setItem('kingRecent', JSON.stringify(r.slice(0, 8))); }
function readFile(p) { return p.startsWith('internal:') ? King.readInternal(p.slice(9)) : King.readText(p); }
function writeFile(p, t) { return p.startsWith('internal:') ? King.writeInternal(p.slice(9), t) : King.writeText(p, t); }
function wipe() { S.rows = null; S.key = null; S.salt = null; }
async function persist() {
  const text = await kingSeal(S.rows, S.key, S.salt);
  if (writeFile(S.path, text)) return;
  // הקובץ לא ניתן לכתיבה (למשל MEGA) – שומרים עותק בתוך האפליקציה וממשיכים איתו
  King.writeInternal(INTERNAL.slice(9), text);
  S.path = INTERNAL; S.name = 'KingBackup-מחסן.kpv (באפליקציה)';
  localStorage.setItem('kingPath', S.path); localStorage.setItem('kingName', S.name); addRecent(S.path, S.name);
  King.toast('לא ניתן לשמור לקובץ המקורי – נשמר עותק באפליקציה');
}
const fail = (m) => { throw new Error(m); };
async function api(p, body, raw) {
  const [path, qs] = p.split('?');
  const q = new URLSearchParams(qs || '');
  const unlocked = () => { if (!S.rows) fail('locked'); S.lastUse = Date.now(); };
  switch (path) {
    case '/api/status': {
      const exists = !!S.path && (S.path.startsWith('internal:') ? King.existsInternal(S.path.slice(9)) : true);
      return { exists, unlocked: !!S.rows, path: S.path, name: S.name, files: recent().map((r) => ({ path: r.path, name: r.name, mtime: r.mtime })) };
    }
    case '/api/select': { wipe(); S.path = body.Path; S.name = body.Name || recent().find((r) => r.path === body.Path)?.name || 'KingBackup'; localStorage.setItem('kingPath', S.path); localStorage.setItem('kingName', S.name); addRecent(S.path, S.name); return { ok: true }; }
    case '/api/create': {
      if ([...body.Pass].length < 8) fail('short');
      if (King.existsInternal(INTERNAL.slice(9))) fail('exists');
      S.salt = crypto.getRandomValues(new Uint8Array(16)); S.key = await kingKey(body.Pass, S.salt); S.rows = [];
      S.path = INTERNAL; S.name = 'KingBackup-מחסן.kpv'; localStorage.setItem('kingPath', S.path); localStorage.setItem('kingName', S.name); addRecent(S.path, S.name);
      await persist(); S.lastUse = Date.now(); return { ok: true };
    }
    case '/api/unlock': {
      if (S.fails >= 5) await new Promise((r) => setTimeout(r, S.fails * 1000));
      const text = readFile(S.path);
      if (!text) fail('missing');
      try { const o = await kingOpen(text, body.Pass); S.rows = o.rows; S.key = o.key; S.salt = o.salt; S.fails = 0; S.lastUse = Date.now(); return { ok: true }; } catch (e) { S.fails++; throw e; }
    }
    case '/api/lock': wipe(); return { ok: true };
    case '/api/entries': unlocked(); return [...S.rows].sort((a, b) => (a.fav !== b.fav ? (a.fav ? -1 : 1) : String(a.title).toLowerCase().localeCompare(String(b.title).toLowerCase())));
    case '/api/save': {
      unlocked();
      const e = { ...body, updated: Math.floor(Date.now() / 1000) };
      if (!e.url && e.kind !== 'license') e.url = knownURL(e.title);
      e.url = normalizeURL(e.url);
      if ((!e.category || e.category === 'כללי') && e.kind !== 'license') e.category = guessCategory(`${e.title} ${e.url}`);
      const i = e.id ? S.rows.findIndex((x) => x.id === e.id) : -1;
      if (i >= 0) S.rows[i] = e; else { e.id = newID(); S.rows.push(e); }
      await persist(); return { id: e.id };
    }
    case '/api/delete': unlocked(); S.rows = S.rows.filter((x) => x.id !== q.get('id')); await persist(); return { ok: true };
    case '/api/import': {
      unlocked();
      let es; try { es = parseCSV(body); } catch { fail('csv'); }
      const k = (e) => `${e.title}|${e.email}${e.username}|${e.password}`.toLowerCase();
      const seen = new Set(S.rows.map(k)); let added = 0;
      for (const e of es) { if (seen.has(k(e))) continue; seen.add(k(e)); e.id = newID(); S.rows.push(e); added++; }
      await persist(); return { added, total: es.length };
    }
    case '/api/changepass': {
      unlocked();
      try { await kingOpen(readFile(S.path), body.Old); } catch { fail('bad-password'); }
      if ([...body.New].length < 8) fail('short');
      S.salt = crypto.getRandomValues(new Uint8Array(16)); S.key = await kingKey(body.New, S.salt); await persist(); return { ok: true };
    }
    case '/api/backup': {
      unlocked();
      const text = await kingSeal(S.rows, S.key, S.salt);
      const d = new Date(); const name = `KingBackup-גיבוי-${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}.kpv`;
      const r = await bridgeCall('saveAs', name, text);
      return r ? { path: r.name } : { canceled: true };
    }
    case '/api/ping':
      if (S.rows && Date.now() - S.lastUse > 10 * 60 * 1000) wipe();
      return { unlocked: !!S.rows };
  }
  fail('unknown');
}
