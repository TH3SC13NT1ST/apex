// Loads the JSON files written by src/export_site.py, decrypting them when the export was encrypted.

export type Manifest = { generated_at: string; encrypted: boolean; files: string[] };

type Box = { encrypted: true; v: number; rounds: number; salt: string; iv: string; ct: string };

const KEY_STORE = "apex.key.v1";

function b64(s: string): Uint8Array<ArrayBuffer> {
  const bin = atob(s);
  const out = new Uint8Array(new ArrayBuffer(bin.length));
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function toB64(buf: ArrayBuffer): string {
  let s = "";
  new Uint8Array(buf).forEach((b) => (s += String.fromCharCode(b)));
  return btoa(s);
}

export async function deriveKey(passphrase: string, salt: Uint8Array<ArrayBuffer>, rounds: number): Promise<ArrayBuffer> {
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(passphrase), "PBKDF2", false, ["deriveBits"]);
  return crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt, iterations: rounds }, base, 256);
}

export async function decryptBox(box: Box, rawKey: ArrayBuffer): Promise<unknown> {
  const key = await crypto.subtle.importKey("raw", rawKey, "AES-GCM", false, ["decrypt"]);
  const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: b64(box.iv) }, key, b64(box.ct));
  return JSON.parse(new TextDecoder().decode(plain));
}

export function rememberedKey(): ArrayBuffer | null {
  const s = localStorage.getItem(KEY_STORE) ?? sessionStorage.getItem(KEY_STORE);
  return s ? b64(s).buffer : null;
}

export function forgetKey() {
  localStorage.removeItem(KEY_STORE);
  sessionStorage.removeItem(KEY_STORE);
}

export async function unlock(passphrase: string, remember: boolean): Promise<ArrayBuffer> {
  // Any encrypted file carries the salt and round count; check the key against it before saving.
  const probe = (await (await fetch(url("system"), { cache: "no-store" })).json()) as Box;
  const key = await deriveKey(passphrase, b64(probe.salt), probe.rounds);
  await decryptBox(probe, key); // throws if the passphrase is wrong
  (remember ? localStorage : sessionStorage).setItem(KEY_STORE, toB64(key));
  return key;
}

function url(name: string) {
  return `./data/${name}.json`;
}

export async function loadManifest(): Promise<Manifest | null> {
  const r = await fetch(url("manifest"), { cache: "no-store" });
  if (!r.ok) return null;
  return r.json();
}

export async function loadFile<T>(name: string, key: ArrayBuffer | null): Promise<T> {
  const r = await fetch(url(name), { cache: "no-store" });
  if (!r.ok) throw new Error(`${name}.json: HTTP ${r.status}`);
  const body = await r.json();
  if (body && body.encrypted) {
    if (!key) throw new Error("locked");
    return (await decryptBox(body as Box, key)) as T;
  }
  return body as T;
}
