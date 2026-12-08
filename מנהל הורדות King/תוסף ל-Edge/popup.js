const APP = 'http://127.0.0.1:9614';
const DEFAULTS = {
  catchAll: true,
  types: 'zip rar 7z tar gz iso exe msi apk mkv mp4 avi mov wmv m4v ts mp3 flac wav m4a aac nzb pdf dmg img bin'
};
const $ = s => document.querySelector(s);

(async () => {
  const s = { ...DEFAULTS, ...(await chrome.storage.local.get(Object.keys(DEFAULTS))) };
  $('#catch').checked = s.catchAll;
  $('#types').value = s.types;
  $('#catch').onchange = () => chrome.storage.local.set({ catchAll: $('#catch').checked });
  $('#types').oninput = () => chrome.storage.local.set({ types: $('#types').value });

  let up = false;
  try {
    const r = await fetch(APP + '/api/ping');
    up = (await r.json()).app === 'king-downloader';
  } catch {}
  $('#dot').className = 'dot ' + (up ? 'on' : 'off');
  $('#st').textContent = up ? 'מחובר למנהל ההורדות' : 'מנהל ההורדות סגור. פתחו אותו מהקיצור במחשב.';
  $('#open').disabled = !up;
  $('#open').style.opacity = up ? 1 : .5;
  $('#open').onclick = () => chrome.tabs.create({ url: APP + '/' });
})();
