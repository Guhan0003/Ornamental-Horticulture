/**
 * A saved address, as the address form and the address cards handle it.
 *
 * The form keeps a *draft*: every field a plain string, the phone as the ten
 * digits the customer typed (PhoneField shows the +91). This file turns a saved
 * address into a draft and back, checks a draft the way the server will
 * (backend/app/schemas/address.py), and lays an address out for reading. No JSX
 * and no network, so all of it is tested under `node --test`.
 */
import { cleanIndianMobile, isIndianMobile } from '../ui/phoneDigits.js'
import { isState } from './states.js'

/** The labels the server takes. Anything else is refused there. */
export const LABELS = Object.freeze(['Home', 'Work', 'Other'])

/** How many addresses one account may keep (MAX_ADDRESSES in services/accounts/addresses.py). */
export const MAX_ADDRESSES = 10

/**
 * The longest each text field may be, matching its column. The server trims
 * before it counts, and so does `validateAddress`.
 */
export const LIMITS = Object.freeze({
  recipient_name: 120,
  line1: 200,
  line2: 200,
  landmark: 120,
  city: 100,
})

/** The fields the form shows, in the order it shows them; the first with a problem gets focus. */
export const FIELD_ORDER = Object.freeze([
  'label',
  'recipient_name',
  'recipient_phone',
  'line1',
  'line2',
  'landmark',
  'pincode',
  'city',
  'state',
])

/* ---------------- drafts ---------------- */

/**
 * A blank form. The person receiving the plants is most often the customer, so
 * their own name and phone are filled in to save typing; both stay editable.
 */
export function emptyDraft(profile = null) {
  return {
    label: 'Home',
    recipient_name: profile?.name?.trim() ?? '',
    recipient_phone: profile?.phone ? cleanIndianMobile(profile.phone) : '',
    line1: '',
    line2: '',
    landmark: '',
    city: '',
    state: '',
    pincode: '',
  }
}

/** A saved address, ready to edit. */
export function draftFromAddress(address) {
  return {
    label: LABELS.includes(address.label) ? address.label : 'Other',
    recipient_name: address.recipient_name ?? '',
    recipient_phone: cleanIndianMobile(address.recipient_phone ?? ''),
    line1: address.line1 ?? '',
    line2: address.line2 ?? '',
    landmark: address.landmark ?? '',
    city: address.city ?? '',
    state: address.state ?? '',
    pincode: address.pincode ?? '',
  }
}

/** What the pincode box keeps of whatever was typed or pasted: digits, at most six. */
export const pincodeDigits = (text) => String(text).replace(/\D/g, '').slice(0, 6)

/** Six digits, and the first is never 0 (is_pincode on the server, isPincode in lib/delivery.js). */
export const isPincode = (value) => /^[1-9]\d{5}$/.test(value)

/* ---------------- checking ---------------- */

const tooLong = (limit) => `Use at most ${limit} characters.`

/**
 * What is wrong with a draft, as `{field: sentence}`; empty when it can be sent.
 *
 * The same rules the server applies, so a customer hears about a missing
 * pincode at once rather than after a round trip. The server still checks
 * everything: this only saves the wait.
 */
export function validateAddress(draft) {
  const errors = {}
  const text = (field) => String(draft[field] ?? '').trim()

  if (!LABELS.includes(draft.label)) errors.label = 'Choose Home, Work or Other.'

  const name = text('recipient_name')
  if (!name) errors.recipient_name = 'Enter the name of the person receiving the plants.'
  else if (name.length > LIMITS.recipient_name) errors.recipient_name = tooLong(LIMITS.recipient_name)

  if (!isIndianMobile(cleanIndianMobile(draft.recipient_phone ?? ''))) {
    errors.recipient_phone = 'Enter a 10-digit Indian mobile number.'
  }

  const line1 = text('line1')
  if (!line1) errors.line1 = 'Enter the flat or house number and the building.'
  else if (line1.length > LIMITS.line1) errors.line1 = tooLong(LIMITS.line1)

  if (text('line2').length > LIMITS.line2) errors.line2 = tooLong(LIMITS.line2)
  if (text('landmark').length > LIMITS.landmark) errors.landmark = tooLong(LIMITS.landmark)

  const city = text('city')
  if (!city) errors.city = 'Enter the city or town.'
  else if (city.length > LIMITS.city) errors.city = tooLong(LIMITS.city)

  if (!isState(draft.state)) errors.state = 'Choose a state or union territory of India.'

  if (!isPincode(String(draft.pincode ?? '').replace(/\s/g, ''))) {
    errors.pincode = 'Enter a 6-digit pincode.'
  }

  return errors
}

/** The first field, in the form's order, that has a problem; null if none. */
export const firstInvalidField = (errors) => FIELD_ORDER.find((field) => errors[field]) ?? null

/* ---------------- sending ---------------- */

/** A checked draft, trimmed and in the shape POST /addresses takes. */
export function toPayload(draft) {
  return {
    label: draft.label,
    recipient_name: draft.recipient_name.trim(),
    recipient_phone: `+91${cleanIndianMobile(draft.recipient_phone)}`,
    line1: draft.line1.trim(),
    line2: draft.line2.trim(),
    landmark: draft.landmark.trim(),
    city: draft.city.trim(),
    state: draft.state,
    pincode: draft.pincode.replace(/\s/g, ''),
  }
}

/**
 * Only what an edit actually changed, for PATCH. Sending the whole address back
 * would work too, but a field the customer never touched is then "changed" as
 * far as anything reading the request is concerned.
 */
export function changedFields(address, payload) {
  const before = toPayload(draftFromAddress(address))
  return Object.fromEntries(Object.entries(payload).filter(([field, value]) => before[field] !== value))
}

/* ---------------- reading ---------------- */

/** "+91 98765 43210", the way people say an Indian mobile out loud. */
export function formatPhone(phone) {
  const digits = cleanIndianMobile(phone ?? '')
  if (digits.length !== 10) return phone ?? ''
  return `+91 ${digits.slice(0, 5)} ${digits.slice(5)}`
}

/**
 * The address as the lines a courier would write on a parcel, without the name
 * and phone (the cards show those on their own). Empty parts are left out
 * rather than leaving a blank line.
 */
export function addressLines(address) {
  const lines = [address.line1, address.line2]
  if (address.landmark) lines.push(`Landmark: ${address.landmark}`)
  const place = [address.city, address.state].filter(Boolean).join(', ')
  lines.push([place, address.pincode].filter(Boolean).join(' '))
  return lines.map((line) => (line ?? '').trim()).filter(Boolean)
}

/** One line, for a place that has room for only one: "12 Lake View, Adyar, Chennai 600020". */
export function addressSummary(address) {
  return [address.line1, address.line2, address.city]
    .map((part) => (part ?? '').trim())
    .filter(Boolean)
    .join(', ')
    .concat(address.pincode ? ` ${address.pincode}` : '')
}

/** The one checkout offers first: the server marks it, and lists it first anyway. */
export const defaultAddress = (addresses) =>
  addresses.find((address) => address.is_default) ?? addresses[0] ?? null

/** Whether another address can be added to `count` saved ones. */
export const canAddAddress = (count) => count < MAX_ADDRESSES

/* ---------------- the pincode hint ---------------- */

/**
 * The state to fill in once a pincode has been looked up: the likeliest one, but
 * only if the customer has not chosen a state already. A choice they made is
 * never overwritten, because the pincode's postal circle is only a guess.
 */
export function suggestedState(currentState, lookup) {
  if (currentState) return currentState
  if (!lookup?.valid) return currentState
  const first = lookup.likely_states?.find(isState)
  return first ?? currentState
}

/**
 * What the form says under the pincode once it is looked up, or null.
 *
 * `{estimate, filled, mismatch}`: the delivery window; the state that was just
 * filled in from it, if one was; and, if the chosen state isn't one the pincode
 * usually belongs to, the one it usually is. A mismatch is a gentle note, never
 * a refusal: postal circles follow the post office's map, not the state's, so a
 * town near a border can rightly be both.
 */
export function pincodeHint({ state, lookup, filled = null }) {
  if (!lookup?.valid) return null
  const likely = lookup.likely_states ?? []
  return {
    estimate: lookup.delivery?.estimate ?? null,
    filled,
    mismatch: state && likely.length && !likely.includes(state) ? likely[0] : null,
  }
}
