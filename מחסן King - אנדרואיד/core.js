'use strict';
/* KingVault/1 – בדיוק הפורמט של התוסף King ל-Edge ושל "מחסן King" במחשב */
const KING_FORMAT = 'KingVault/1';
const enc = new TextEncoder();
const b64 = (u8) => { let s = ''; for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000)); return btoa(s); };
const unb64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
const kingAAD = (salt) => new Uint8Array([...enc.encode(KING_FORMAT), ...salt]);

async function kingKey(pass, salt) {
  const pw = enc.encode(pass);
  const material = await crypto.subtle.importKey('raw', pw, 'PBKDF2', false, ['deriveKey']);
  pw.fill(0);
  return crypto.subtle.deriveKey({ name: 'PBKDF2', salt, iterations: 600000, hash: 'SHA-256' }, material, { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']);
}

async function kingOpen(text, pass) {
  let doc;
  try { doc = JSON.parse(text); } catch { throw new Error('corrupt'); }
  if (!doc || doc.format !== KING_FORMAT) throw new Error('corrupt');
  const salt = unb64(doc.salt); const nonce = unb64(doc.nonce); const tag = unb64(doc.tag); const data = unb64(doc.data);
  if (salt.length !== 16 || nonce.length !== 12 || tag.length !== 16) throw new Error('corrupt');
  const key = await kingKey(pass, salt);
  const ct = new Uint8Array(data.length + 16); ct.set(data); ct.set(tag, data.length);
  let plain;
  try { plain = new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: nonce, additionalData: kingAAD(salt) }, key, ct)); } catch { throw new Error('bad-password'); }
  const rows = JSON.parse(new TextDecoder().decode(plain));
  plain.fill(0);
  if (!Array.isArray(rows)) throw new Error('corrupt');
  for (const r of rows) {
    if (!r.id) r.id = newID();
    if (!r.kind) r.kind = 'account';
    if (!r.title) r.title = hostOf(r.url || '');
  }
  return { rows, key, salt };
}

async function kingSeal(rows, key, salt) {
  const out = rows.map((r) => {
    const x = { id: '', kind: 'account', title: '', category: '', url: '', email: '', username: '', password: '', phone: '', license: '', notes: '', fav: false, updated: 0, ...r };
    if (!x.username && x.email && x.kind !== 'license') x.username = x.email; // התוסף ממלא את "username"
    return x;
  });
  const pt = enc.encode(JSON.stringify(out));
  const nonce = crypto.getRandomValues(new Uint8Array(12));
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv: nonce, additionalData: kingAAD(salt) }, key, pt));
  pt.fill(0);
  const n = ct.length - 16;
  return JSON.stringify({ format: KING_FORMAT, salt: b64(salt), nonce: b64(nonce), tag: b64(ct.subarray(n)), data: b64(ct.subarray(0, n)) });
}

function newID() { const a = 'abcdefghijklmnopqrstuvwxyz0123456789'; return [...crypto.getRandomValues(new Uint8Array(10))].map((x) => a[x % a.length]).join(''); }
function hostOf(u) { return String(u).replace(/^https?:\/\//, '').replace(/^www\./, '').split('/')[0]; }
function normalizeURL(u) { u = String(u || '').trim(); return !u || u.includes('://') ? u : `https://${u}`; }
const KNOWN = { mega: 'https://mega.nz', gmail: 'https://accounts.google.com', google: 'https://accounts.google.com', youtube: 'https://accounts.google.com', outlook: 'https://login.live.com', hotmail: 'https://login.live.com', microsoft: 'https://login.live.com', walla: 'https://friends.walla.co.il', facebook: 'https://www.facebook.com', instagram: 'https://www.instagram.com', tiktok: 'https://www.tiktok.com', netflix: 'https://www.netflix.com', spotify: 'https://accounts.spotify.com', steam: 'https://store.steampowered.com', ea: 'https://www.ea.com', epic: 'https://www.epicgames.com', apple: 'https://appleid.apple.com', icloud: 'https://www.icloud.com', paypal: 'https://www.paypal.com', amazon: 'https://www.amazon.com', aliexpress: 'https://login.aliexpress.com', hebits: 'https://hebits.net', chatgpt: 'https://chatgpt.com', claude: 'https://claude.ai', github: 'https://github.com', discord: 'https://discord.com', telegram: 'https://web.telegram.org', yahoo: 'https://login.yahoo.com' };
function knownURL(title) { const t = String(title || '').toLowerCase().trim(); for (const k of Object.keys(KNOWN)) if (t === k || t.startsWith(`${k} `) || t.startsWith(`${k}.`)) return KNOWN[k]; return ''; }
function guessCategory(s) {
  s = String(s).toLowerCase();
  const has = (...xs) => xs.some((x) => s.includes(x));
  if (has('gmail', 'outlook', 'hotmail', 'yahoo', 'mail', 'walla')) return 'מייל';
  if (has('hebits', 'iptorrent', 'fuzer', 'nzb', 'usenet', 'tweaknews', 'torrent', 'mega')) return 'הורדות';
  if (has('bank', 'leumi', 'hapoalim', 'discount', 'mizrahi', 'paypal', 'isracard', 'max.co', 'cal-online', 'bit.co', 'ביט')) return 'בנק וכסף';
  if (has('netflix', 'spotify', 'disney', 'youtube', 'apple', 'yes.co', 'hot.net', 'partner', 'cellcom', 'amazon')) return 'מנויים';
  if (has('facebook', 'instagram', 'tiktok', 'twitter', '//x.com', 'whatsapp', 'telegram', 'discord')) return 'רשתות';
  if (has('steam', 'epic', 'ea.com', 'origin', 'xbox', 'playstation', 'battle.net', 'ubisoft')) return 'משחקים';
  if (has('hebits', 'iptorrent', 'fuzer', 'nzb', 'usenet', 'tweaknews', 'torrent', 'mega')) return 'הורדות';
  return 'כללי';
}
function parseCSV(text) {
  text = text.replace(/^﻿/, '');
  const rows = []; let row = []; let f = ''; let q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) { if (c === '"') { if (text[i + 1] === '"') { f += '"'; i++; } else q = false; } else f += c; }
    else if (c === '"') q = true;
    else if (c === ',') { row.push(f); f = ''; }
    else if (c === '\n' || c === '\r') { if (c === '\r' && text[i + 1] === '\n') i++; row.push(f); rows.push(row); row = []; f = ''; }
    else f += c;
  }
  if (f || row.length) { row.push(f); rows.push(row); }
  if (rows.length < 2) throw new Error('csv');
  const col = {}; rows[0].forEach((h, i) => { col[h.trim().toLowerCase()] = i; });
  const get = (r, ...ns) => { for (const n of ns) if (col[n] !== undefined && r[col[n]] !== undefined) return r[col[n]].trim(); return ''; };
  const out = [];
  for (const r of rows.slice(1)) {
    const e = { kind: 'account', title: get(r, 'name', 'title'), url: get(r, 'url', 'login_uri', 'website'), password: get(r, 'password', 'login_password'), notes: get(r, 'note', 'notes', 'extra', 'comment'), email: '', username: '' };
    const user = get(r, 'username', 'login_username', 'user', 'login');
    if (user.includes('@')) e.email = user; else e.username = user;
    if (!e.title) e.title = hostOf(e.url);
    if (!e.title && !user && !e.password) continue;
    e.category = guessCategory(`${e.title} ${e.url}`);
    out.push(e);
  }
  return out;
}
if (typeof module !== 'undefined') module.exports = { kingOpen, kingSeal, kingKey, parseCSV, knownURL, normalizeURL, guessCategory, newID };
