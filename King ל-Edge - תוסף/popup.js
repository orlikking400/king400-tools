import {openVault, httpsOrigin} from './vault.mjs';

const unlock = document.querySelector('#unlock');
const fill = document.querySelector('#fill');
const status = document.querySelector('[role=status]');
const accounts = fill.querySelector('select');
let selection;
let expiry;

function clearSelection() {
  clearTimeout(expiry);
  selection = undefined;
  accounts.replaceChildren();
  fill.hidden = true;
  unlock.hidden = false;
}

unlock.addEventListener('submit', async event => {
  event.preventDefault();
  const button = unlock.querySelector('button');
  const password = unlock.querySelector('[type=password]');
  button.disabled = true;
  status.textContent = '';
  try {
    const [tab] = await chrome.tabs.query({active: true, currentWindow: true});
    const origin = httpsOrigin(tab?.url);
    if (!origin || tab.id == null) {
      status.textContent = 'פתח אתר HTTPS בכרטיסייה הפעילה.';
      return;
    }
    const rows = await openVault(unlock.querySelector('[type=file]').files[0], password.value);
    const matches = rows.filter(row => row && typeof row.password === 'string' &&
      row.password && typeof row.username === 'string' && httpsOrigin(row.url) === origin);
    if (!matches.length) {
      status.textContent = 'לא נמצא חשבון לכתובת האתר הזו בגיבוי.';
      return;
    }
    selection = {tabId: tab.id, url: tab.url, matches};
    document.querySelector('#site').textContent = origin;
    matches.forEach((row, index) =>
      accounts.add(new Option(row.username || '(ללא שם משתמש)', String(index))));
    unlock.hidden = true;
    fill.hidden = false;
    expiry = setTimeout(() => {
      clearSelection();
      status.textContent = 'פג הזמן לבחירת חשבון. פתח את הגיבוי מחדש.';
    }, 60000);
  } catch {
    status.textContent = 'פתיחת הגיבוי נכשלה. בדוק את הקובץ ואת הסיסמה הראשית.';
  } finally {
    unlock.reset();
    button.disabled = false;
  }
});

fill.addEventListener('submit', async event => {
  event.preventDefault();
  if (!selection) return;
  const {tabId, url, matches} = selection;
  const {username, password} = matches[Number(accounts.value)];
  clearSelection();
  const button = unlock.querySelector('button');
  button.disabled = true;
  try {
    const [tab] = await chrome.tabs.query({active: true, currentWindow: true});
    if (tab?.id !== tabId || tab.url !== url) {
      status.textContent = 'הכרטיסייה השתנתה. פתח את התוסף מחדש באתר הכניסה.';
      return;
    }
    const [{result}] = await chrome.scripting.executeScript({
      target: {tabId},
      func: fillLogin,
      args: [url, username, password],
    });
    status.textContent = result ? 'הפרטים מולאו. אפשר ללחוץ על כניסה באתר.' :
      'לא נמצא טופס כניסה מתאים. פתח את עמוד הכניסה ונסה שוב.';
  } catch {
    status.textContent = 'Edge לא אפשר מילוי בדף הזה.';
  } finally {
    button.disabled = false;
  }
});

function fillLogin(url, username, password) {
  if (location.href !== url || location.protocol !== 'https:') return false;
  const usable = input => !input.matches(':disabled') && !input.readOnly &&
    input.getClientRects().length > 0 && getComputedStyle(input).visibility === 'visible';
  const passwords = [...document.querySelectorAll('input[type=password]')].filter(usable);
  if (passwords.length !== 1) return false;
  const secret = passwords[0];
  if (secret.autocomplete.split(/\s+/).includes('new-password') || secret.value) return false;
  if (!secret.form || new URL(secret.form.action, location.href).origin !== location.origin) return false;
  const form = secret.form;
  const candidates = [...form.elements].filter(input => input instanceof HTMLInputElement &&
    ['text', 'email', 'tel'].includes(input.type) && usable(input) &&
    !input.autocomplete.split(/\s+/).includes('one-time-code') &&
    Boolean(input.compareDocumentPosition(secret) & Node.DOCUMENT_POSITION_FOLLOWING));
  const named = candidates.filter(input => input.autocomplete.split(/\s+/).includes('username'));
  const users = named.length ? named : candidates;
  if (users.length > 1 || (users[0]?.value && users[0].value !== username)) return false;

  const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
  const user = users[0];
  if (user && username) setValue.call(user, username);
  setValue.call(secret, password);
  for (const field of user && username ? [user, secret] : [secret]) {
    field.dispatchEvent(new Event('input', {bubbles: true}));
    field.dispatchEvent(new Event('change', {bubbles: true}));
  }
  return true;
}
