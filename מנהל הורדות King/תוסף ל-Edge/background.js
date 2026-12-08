// מנהל הורדות King - תוסף ל-Edge
// 1. קליק ימני על קישור -> "הורדה עם King"
// 2. תפיסה אוטומטית: כשמתחילה הורדה של קובץ מהסוגים ברשימה, היא עוברת למנהל ההורדות.
//    אם מנהל ההורדות לא פתוח - ההורדה נשארת ב-Edge כרגיל.

const APP = 'http://127.0.0.1:9614';
const DEFAULTS = {
  catchAll: true,
  types: 'zip rar 7z tar gz iso exe msi apk mkv mp4 avi mov wmv m4v ts mp3 flac wav m4a aac nzb pdf dmg img bin'
};

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: 'king-link', title: 'הורדה עם King', contexts: ['link', 'video', 'audio', 'image'] });
  chrome.contextMenus.create({ id: 'king-page', title: 'הורדת כל הקישורים לקבצים בדף עם King', contexts: ['page'] });
});

async function settings() {
  return { ...DEFAULTS, ...(await chrome.storage.local.get(Object.keys(DEFAULTS))) };
}

async function cookiesFor(url) {
  try {
    const list = await chrome.cookies.getAll({ url });
    return list.map(c => `${c.name}=${c.value}`).join('; ');
  } catch { return ''; }
}

async function send(urls, extra = {}) {
  const first = urls[0];
  const body = {
    urls,
    referer: extra.referer || '',
    cookies: await cookiesFor(first),
    ua: navigator.userAgent,
    filename: extra.filename || undefined
  };
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), 2000);
  try {
    const r = await fetch(APP + '/api/add', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body), signal: ctl.signal
    });
    return r.ok;
  } catch { return false; }
  finally { clearTimeout(t); }
}

function notify(msg) {
  chrome.notifications.create({ type: 'basic', iconUrl: 'icons/128.png', title: 'מנהל הורדות King', message: msg });
}

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId === 'king-link') {
    const url = info.linkUrl || info.srcUrl;
    if (!url || !/^(https?|ftp):/i.test(url)) return notify('אי אפשר להוריד את הקישור הזה.');
    const ok = await send([url], { referer: info.pageUrl });
    notify(ok ? 'ההורדה נשלחה למנהל ההורדות.' : 'מנהל ההורדות לא פתוח. פתחו אותו ונסו שוב.');
  }
  if (info.menuItemId === 'king-page' && tab?.id) {
    const s = await settings();
    const exts = s.types.toLowerCase().split(/[\s,]+/).filter(Boolean);
    const [{ result: links } = {}] = await chrome.scripting?.executeScript?.({
      target: { tabId: tab.id }, func: () => [...document.links].map(a => a.href)
    }) || [{}];
    const files = [...new Set((links || []).filter(u => /^(https?|ftp):/i.test(u) && exts.includes(extOf(u))))];
    if (!files.length) return notify('לא נמצאו בדף קישורים לקבצים.');
    const ok = await send(files, { referer: info.pageUrl });
    notify(ok ? `נשלחו ${files.length} הורדות.` : 'מנהל ההורדות לא פתוח. פתחו אותו ונסו שוב.');
  }
});

function extOf(u) {
  try {
    const p = decodeURIComponent(new URL(u).pathname);
    const m = p.match(/\.([a-z0-9]{1,5})$/i);
    return m ? m[1].toLowerCase() : '';
  } catch { return ''; }
}

const MIME_OK = /^(application\/(zip|x-rar|vnd\.rar|x-7z|x-msdownload|x-msi|octet-stream|x-iso9660|vnd\.android|pdf|x-nzb|gzip|x-tar)|video\/|audio\/)/i;
const handled = new Set();

chrome.downloads.onCreated.addListener(async item => {
  if (handled.has(item.id)) return;
  const url = item.finalUrl || item.url;
  if (!/^(https?|ftp):/i.test(url)) return;               // blob:, data: וכו' נשארים ב-Edge
  const s = await settings();
  if (!s.catchAll) return;
  const exts = s.types.toLowerCase().split(/[\s,]+/).filter(Boolean);
  const name = item.filename ? item.filename.split(/[\\/]/).pop() : '';
  const ext = (name.match(/\.([a-z0-9]{1,5})$/i) || [])[1]?.toLowerCase() || extOf(url);
  if (!exts.includes(ext) && !(ext === '' && MIME_OK.test(item.mime || ''))) return;
  handled.add(item.id);
  const ok = await send([url], { referer: item.referrer, filename: name || undefined });
  if (ok) {
    try { await chrome.downloads.cancel(item.id); } catch {}
    try { await chrome.downloads.erase({ id: item.id }); } catch {}
  }
});
