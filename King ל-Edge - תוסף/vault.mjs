const format = 'KingVault/1';
const encoder = new TextEncoder();
export const maxBytes = 32 * 1024 * 1024;

export async function openVault(file, password) {
  if (file.size > maxBytes) throw new Error('Vault too large');
  const document = JSON.parse(await file.text());
  if (document.format !== format) throw new Error('Unknown vault format');
  const decode = field => Uint8Array.from(atob(document[field]), char => char.charCodeAt(0));
  const salt = decode('salt');
  const nonce = decode('nonce');
  const tag = decode('tag');
  const data = decode('data');
  if (salt.length !== 16 || nonce.length !== 12 || tag.length !== 16) {
    throw new Error('Invalid vault header');
  }
  const ciphertext = new Uint8Array(data.length + tag.length);
  ciphertext.set(data);
  ciphertext.set(tag, data.length);
  const passwordBytes = encoder.encode(password);
  let material;
  try {
    material = await crypto.subtle.importKey('raw', passwordBytes, 'PBKDF2', false, ['deriveKey']);
  } finally {
    passwordBytes.fill(0);
  }
  const key = await crypto.subtle.deriveKey(
    {name: 'PBKDF2', salt, iterations: 600000, hash: 'SHA-256'}, material,
    {name: 'AES-GCM', length: 256}, false, ['decrypt'],
  );
  const aad = new Uint8Array([...encoder.encode(format), ...salt]);
  const plain = new Uint8Array(await crypto.subtle.decrypt(
    {name: 'AES-GCM', iv: nonce, additionalData: aad}, key, ciphertext,
  ));
  try {
    const rows = JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(plain));
    if (!Array.isArray(rows)) throw new Error('Invalid entries');
    return rows;
  } finally {
    plain.fill(0);
  }
}

export function httpsOrigin(value) {
  try {
    const url = new URL(value);
    if (url.protocol === 'https:' && !url.username && !url.password) return url.origin;
  } catch {
    // Invalid and incomplete URLs are ineligible.
  }
  return null;
}
