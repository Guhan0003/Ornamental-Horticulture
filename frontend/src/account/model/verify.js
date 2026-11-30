/**
 * Adding or changing an email or phone: the rules behind the account page's
 * "enter it, get a code, type the code" flow (pages/overview/VerifyFlow.jsx).
 *
 * The server proves the address with a code and decides everything that matters;
 * this checks only what can be told before asking it, words the answers it can
 * give, and counts down to when another code may be sent.
 */
import { cleanIndianMobile, isIndianMobile } from '../ui/phoneDigits.js'
import { formatPhone } from './address.js'

/** How many digits the code has (OTP_LENGTH on the server, 6 unless changed there). */
export const CODE_LENGTH = 6

/** The longest destination the server takes (CodeRequest.destination). */
export const DESTINATION_MAX = 254

// Something@something.something, and nothing more ambitious: the code itself is
// what proves an email works, so a stricter pattern would only refuse real ones.
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

/** What the field asks for, per channel. */
export const WORDS = Object.freeze({
  email: { noun: 'email', field: 'Email address', taken: 'That email is already on another account.' },
  phone: { noun: 'phone number', field: 'Mobile number', taken: 'That phone number is already on another account.' },
})

/**
 * A destination as typed, checked and put in the form the server stores, so it
 * can be compared with the one already on the account. `{value, error}`; for a
 * phone, `value` is +91 and ten digits.
 */
export function validateDestination(channel, text, current = null) {
  if (channel === 'phone') {
    const digits = cleanIndianMobile(text ?? '')
    if (!isIndianMobile(digits)) return { value: null, error: 'Enter a 10-digit Indian mobile number.' }
    const value = `+91${digits}`
    if (current && value === current) return { value, error: 'That is already the number on your account.' }
    return { value, error: null }
  }

  const value = String(text ?? '').trim().toLowerCase()
  if (!value) return { value: null, error: 'Enter your email address.' }
  if (value.length > DESTINATION_MAX || !EMAIL.test(value)) {
    return { value: null, error: 'Enter a valid email address.' }
  }
  if (current && value === current.toLowerCase()) {
    return { value, error: 'That is already the email on your account.' }
  }
  return { value, error: null }
}

/**
 * One sentence for a failed send or confirm.
 *
 * A 409 is said in our own words, the same every time, because it is the one a
 * customer most needs to understand: the address belongs to another account
 * (perhaps their own older one), so they should sign in with it there instead.
 * Everything else the server already words for a customer.
 */
export function verifyErrorMessage(error, channel) {
  if (error?.status === 409) return WORDS[channel]?.taken ?? 'That is already on another account.'
  return error?.message || 'Something went wrong. Please try again.'
}

/**
 * Seconds to wait before another code may be asked for: from the server's
 * `resend_after` after a send, or from a refusal's Retry-After. Null for none.
 */
export function waitSeconds({ sent = null, error = null } = {}) {
  const seconds = Number(sent?.resend_after ?? error?.retryAfter ?? 0)
  return Number.isFinite(seconds) && seconds > 0 ? Math.ceil(seconds) : null
}

/** Whole seconds from `now` until `deadline` (both in ms), never below zero. */
export const secondsLeft = (deadline, now) => Math.max(0, Math.ceil((deadline - now) / 1000))

/** "0:45", "2:05": short enough for a button. */
export function formatWait(seconds) {
  const whole = Math.max(0, Math.ceil(seconds))
  const minutes = Math.floor(whole / 60)
  const rest = String(whole % 60).padStart(2, '0')
  return `${minutes}:${rest}`
}

/** Whether a typed code is complete, so it can be sent without a button press. */
export const isCompleteCode = (code) => new RegExp(`^\\d{${CODE_LENGTH}}$`).test(code ?? '')

/** How the destination reads in "We sent a code to …". */
export const shownDestination = (channel, value) => (channel === 'phone' ? formatPhone(value) : value)
