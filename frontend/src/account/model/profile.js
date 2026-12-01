/**
 * The customer's own details on the account page: their name, how their email
 * and phone are shown, and what deleting the account needs. Plain functions, so
 * the rules are tested without a browser.
 */
import { cleanIndianMobile } from '../ui/phoneDigits.js'
import { formatPhone } from './address.js'

/** The longest a name may be (Text(120) in schemas/account_profile.py). */
export const NAME_MAX = 120

/** What the customer types to confirm deleting their account; the server wants exactly this. */
export const DELETE_WORD = 'DELETE'

/** The heading on the account page: their name, or a neutral one until they give it. */
export const displayName = (profile) => profile?.name?.trim() || 'Your account'

/**
 * A name as typed, checked the way the server checks it: trimmed, then 1 to 120
 * characters. `{value, error}`; `value` is what to send when there is no error.
 */
export function validateName(text) {
  const value = String(text ?? '').trim()
  if (!value) return { value, error: 'Enter your name.' }
  if (value.length > NAME_MAX) return { value, error: `Use at most ${NAME_MAX} characters.` }
  return { value, error: null }
}

/**
 * How the page shows one way of reaching the customer.
 *
 * `{value, shown, verified, action}`: `shown` is the value laid out for reading,
 * and `action` the button's word: "Add" when there is none, "Verify" when there
 * is one not yet proved (a mobile doesn't count towards a first order until it is,
 * and order emails go only to a proved email), and
 * "Change" otherwise.
 */
export function contactStatus(profile, channel) {
  const value = (channel === 'email' ? profile?.email : profile?.phone) || null
  const verified = Boolean(value && (channel === 'email' ? profile?.email_verified : profile?.phone_verified))
  return {
    value,
    shown: value ? (channel === 'phone' ? formatPhone(value) : value) : null,
    verified,
    action: !value ? 'Add' : verified ? 'Change' : 'Verify',
  }
}

/**
 * What the verify box starts with: an unproved email or phone already on the
 * account, ready to be sent a code (a phone as the ten digits PhoneField takes);
 * otherwise nothing, because "Add" and "Change" are about a new one.
 */
export function verifyPrefill(status, channel) {
  if (status.verified || !status.value) return ''
  return channel === 'phone' ? cleanIndianMobile(status.value) : status.value
}

/** The line under the heading: who they are signed in as. */
export function signedInAs(profile) {
  if (profile?.email) return profile.email
  if (profile?.phone) return formatPhone(profile.phone)
  return null
}

/**
 * Whether the delete box holds the word. Spaces around it are forgiven (a phone
 * keyboard adds one after a word); the word itself must be exact, because typing
 * it is the point.
 */
export const isDeleteConfirmed = (text) => String(text ?? '').trim() === DELETE_WORD
