/**
 * How a signed-in customer is named on screen: in the account button, its
 * accessible name, and the "Signed in as …" line. Plain functions, so the odd
 * cases (no name yet, a phone-only account, a name in Tamil) can be tested.
 */

/** "+91 98765 43210" for a stored +919876543210; anything else as it is. */
function readablePhone(phone) {
  const match = /^\+91(\d{5})(\d{5})$/.exec(phone || '')
  return match ? `+91 ${match[1]} ${match[2]}` : phone || ''
}

/** The best name there is: their own, else their email, else their phone. Empty if none. */
export function displayName(user) {
  if (!user) return ''
  const name = String(user.name || '').trim()
  if (name) return name
  if (user.email) return String(user.email)
  return readablePhone(user.phone)
}

/**
 * The first letter of their name or email, for the round account button, or ''
 * when there is nothing to take one from (a phone-only account with no name).
 *
 * A "letter" is a whole grapheme, so a Devanagari or Tamil name keeps its
 * vowel sign instead of being cut in half.
 */
export function initialOf(user) {
  const source = String(user?.name || '').trim() || String(user?.email || '').trim()
  if (!source) return ''
  const Segmenter = globalThis.Intl?.Segmenter
  const first = Segmenter
    ? new Segmenter(undefined, { granularity: 'grapheme' }).segment(source)[Symbol.iterator]().next().value?.segment
    : Array.from(source)[0]
  return (first || '').toLocaleUpperCase()
}

/** The account button's accessible name: "Your account, Asha". */
export function accountLabel(user) {
  const name = displayName(user)
  return name ? `Your account, ${name}` : 'Your account'
}

/** The short confirmation after signing in. */
export function signedInNotice(user) {
  const name = displayName(user)
  const who = name ? `Signed in as ${name}` : 'Signed in'
  return user?.is_new ? `Welcome to StomatalWorld. ${who}.` : `${who}.`
}
