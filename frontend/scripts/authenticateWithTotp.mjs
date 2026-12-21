import { createHmac } from 'node:crypto';
import { readFileSync } from 'node:fs';
import path from 'node:path';

function readSetting(root, name) {
  if (process.env[name]) return process.env[name];
  const contents = readFileSync(path.join(root, '.env'), 'utf8');
  const value = contents.match(new RegExp(`^${name}=(.*)$`, 'm'))?.[1];
  return value?.trim().replace(/^["']|["']$/g, '') || '';
}

function decodeBase32(secret) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  let bits = 0;
  let value = 0;
  const bytes = [];
  for (const character of secret.toUpperCase().replace(/=+$/g, '')) {
    const digit = alphabet.indexOf(character);
    if (digit < 0) throw new Error('Invalid screenshot TOTP secret');
    value = (value << 5) | digit;
    bits += 5;
    if (bits >= 8) {
      bytes.push((value >>> (bits - 8)) & 0xff);
      bits -= 8;
    }
  }
  return Buffer.from(bytes);
}

function currentTotp(secret) {
  const counter = BigInt(Math.floor(Date.now() / 30_000));
  const counterBuffer = Buffer.alloc(8);
  counterBuffer.writeBigUInt64BE(counter);
  const digest = createHmac('sha1', decodeBase32(secret)).update(counterBuffer).digest();
  const offset = digest[digest.length - 1] & 0x0f;
  const value = digest.readUInt32BE(offset) & 0x7fffffff;
  return String(value % 1_000_000).padStart(6, '0');
}

export async function authenticateWithTotp(context, baseUrl, repositoryRoot) {
  const email = readSetting(repositoryRoot, 'SCREENSHOT_AUTH_EMAIL');
  const password = readSetting(repositoryRoot, 'SCREENSHOT_AUTH_PASSWORD');
  const secret = readSetting(repositoryRoot, 'SCREENSHOT_AUTH_TOTP_SECRET');
  if (!email || !password || !secret) {
    throw new Error(
      'Set SCREENSHOT_AUTH_EMAIL, SCREENSHOT_AUTH_PASSWORD, and SCREENSHOT_AUTH_TOTP_SECRET'
    );
  }

  const response = await context.request.post(`${baseUrl}/api/v1/auth/login`, {
    headers: { 'Content-Type': 'application/json' },
    data: { email, password, mfa_code: currentTotp(secret) },
  });
  if (!response.ok()) throw new Error(`Account sign-in failed (${response.status()})`);
  return response;
}
