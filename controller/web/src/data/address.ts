export function validDialIP(value: string) {
  if (value.includes(':')) {
    if (!/^[a-f0-9:]+$/.test(value) || value === '::' || /^ff[a-f0-9]{2}:/.test(value) || value.startsWith('::ffff:')) return false
    try { return new URL('https://[' + value + ']').hostname === '[' + value + ']' }
    catch { return false }
  }
  const octets = value.split('.')
  return value !== '0.0.0.0' && octets.length === 4 &&
    octets.every(n => /^(0|[1-9]\d{0,2})$/.test(n) && +n <= 255) &&
    !(Number(octets[0]) >= 224 && Number(octets[0]) <= 239)
}
