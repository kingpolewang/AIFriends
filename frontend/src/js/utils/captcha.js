// This local challenge is a form check only; the server must verify any anti-abuse challenge.
const ALPHABET = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ'
const LIFETIME = 5 * 60 * 1000

export function createCaptcha(now = Date.now()) {
  const bytes = new Uint8Array(52)
  globalThis.crypto.getRandomValues(bytes)
  const code = Array.from(bytes.slice(0, 4), value => ALPHABET[value % ALPHABET.length]).join('')
  return {
    code,
    expiresAt: now + LIFETIME,
    glyphs: Array.from(code, (char, index) => ({char, x: 15 + index * 29, y: 33 + bytes[4 + index] % 5 - 2, angle: bytes[8 + index] % 19 - 9})),
    lines: Array.from({length: 3}, (_, index) => `M 0 ${bytes[12 + index] % 48} Q 66 ${bytes[15 + index] % 48} 132 ${bytes[18 + index] % 48}`),
    dots: Array.from({length: 15}, (_, index) => ({x: bytes[21 + index * 2] % 132, y: bytes[22 + index * 2] % 48})),
  }
}

export function captchaStatus(challenge, input, now = Date.now()) {
  if (!challenge || now >= challenge.expiresAt) return 'expired'
  const value = String(input || '').trim().toUpperCase()
  if (!value) return 'empty'
  return value === challenge.code ? 'valid' : 'mismatch'
}
