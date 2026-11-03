const COOKIE = "ush_session";
const TTL_SECONDS = 60 * 60 * 12;

export function sessionCookieName() {
  return COOKIE;
}

export function sessionMaxAge() {
  return TTL_SECONDS;
}

function bytesToBase64Url(bytes: ArrayBuffer) {
  const view = new Uint8Array(bytes);
  let binary = "";
  for (const byte of view) binary += String.fromCharCode(byte);
  return btoa(binary).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
}

async function hmac(secret: string, data: string) {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  return crypto.subtle.sign("HMAC", key, new TextEncoder().encode(data));
}

export async function issueSession(secret: string, now = Date.now()) {
  const exp = Math.floor(now / 1000) + TTL_SECONDS;
  const payload = `v1.${exp}`;
  const signature = bytesToBase64Url(await hmac(secret, payload));
  return `${payload}.${signature}`;
}

export async function sessionIsValid(token: string | undefined, secret: string | undefined) {
  if (!token || !secret) return false;
  const parts = token.split(".");
  if (parts.length !== 3 || parts[0] !== "v1") return false;
  const payload = `${parts[0]}.${parts[1]}`;
  const expected = bytesToBase64Url(await hmac(secret, payload));
  if (expected.length !== parts[2].length) return false;
  let diff = 0;
  for (let i = 0; i < expected.length; i += 1) {
    diff |= expected.charCodeAt(i) ^ parts[2].charCodeAt(i);
  }
  if (diff !== 0) return false;
  const exp = Number(parts[1]);
  return Number.isFinite(exp) && exp > Math.floor(Date.now() / 1000);
}

export async function passwordsMatch(provided: string, expected: string, secret: string) {
  if (!provided || !expected || !secret) return false;
  const left = new Uint8Array(await hmac(secret, `password.${provided}`));
  const right = new Uint8Array(await hmac(secret, `password.${expected}`));
  if (left.length !== right.length) return false;
  let diff = 0;
  for (let i = 0; i < left.length; i += 1) diff |= left[i] ^ right[i];
  return diff === 0;
}
