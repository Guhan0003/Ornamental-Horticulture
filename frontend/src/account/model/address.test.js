// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  FIELD_ORDER,
  LABELS,
  LIMITS,
  MAX_ADDRESSES,
  addressLines,
  addressSummary,
  canAddAddress,
  changedFields,
  defaultAddress,
  draftFromAddress,
  emptyDraft,
  firstInvalidField,
  formatPhone,
  isPincode,
  pincodeDigits,
  pincodeHint,
  suggestedState,
  toPayload,
  validateAddress,
} from './address.js'
import { readServerFile } from './serverSource.js'

const good = () => ({
  label: 'Home',
  recipient_name: 'Asha Raman',
  recipient_phone: '9876543210',
  line1: 'Flat 4B, Lake View Apartments',
  line2: '12 Second Main Road, Adyar',
  landmark: 'Opposite the park',
  city: 'Chennai',
  state: 'Tamil Nadu',
  pincode: '600020',
})

const saved = (fields = {}) => ({
  id: 7,
  label: 'Home',
  recipient_name: 'Asha Raman',
  recipient_phone: '+919876543210',
  line1: 'Flat 4B, Lake View Apartments',
  line2: '12 Second Main Road, Adyar',
  landmark: 'Opposite the park',
  city: 'Chennai',
  district: '',
  state: 'Tamil Nadu',
  pincode: '600020',
  country: 'IN',
  is_default: true,
  delivery: { region: 'near', estimate: '1–3 working days' },
  ...fields,
})

/* ---------------- drafts ---------------- */

test('a blank form starts as Home with the customer as the recipient', () => {
  const draft = emptyDraft({ name: '  Asha  ', phone: '+919876543210' })
  assert.equal(draft.label, 'Home')
  assert.equal(draft.recipient_name, 'Asha')
  // PhoneField shows +91 itself, so the draft holds the ten digits only.
  assert.equal(draft.recipient_phone, '9876543210')
  assert.equal(draft.state, '')
})

test('a blank form without a profile is simply blank', () => {
  const draft = emptyDraft()
  assert.equal(draft.recipient_name, '')
  assert.equal(draft.recipient_phone, '')
  assert.deepEqual(Object.keys(draft).sort(), [...FIELD_ORDER].sort())
})

test('a saved address becomes a draft with the phone as ten digits', () => {
  const draft = draftFromAddress(saved())
  assert.equal(draft.recipient_phone, '9876543210')
  assert.equal(draft.line1, 'Flat 4B, Lake View Apartments')
  assert.deepEqual(Object.keys(draft).sort(), [...FIELD_ORDER].sort())
})

test('an unknown label on a saved address is shown as Other', () => {
  assert.equal(draftFromAddress(saved({ label: 'Mum' })).label, 'Other')
})

test('the pincode box keeps six digits of whatever was typed', () => {
  assert.equal(pincodeDigits('600 020'), '600020')
  assert.equal(pincodeDigits('6000201'), '600020')
  assert.equal(pincodeDigits('abc'), '')
})

test('a pincode is six digits not starting with 0', () => {
  assert.ok(isPincode('600020'))
  assert.equal(isPincode('060020'), false)
  assert.equal(isPincode('60002'), false)
  assert.equal(isPincode('6000200'), false)
})

/* ---------------- checking ---------------- */

test('a complete address has no problems', () => {
  assert.deepEqual(validateAddress(good()), {})
})

test('street, area and landmark may be left out', () => {
  assert.deepEqual(validateAddress({ ...good(), line2: '', landmark: '   ' }), {})
})

test('every required field is asked for, in plain words', () => {
  const errors = validateAddress({
    label: 'Home',
    recipient_name: '   ',
    recipient_phone: '',
    line1: '',
    line2: '',
    landmark: '',
    city: ' ',
    state: '',
    pincode: '',
  })
  assert.deepEqual(Object.keys(errors).sort(), ['city', 'line1', 'pincode', 'recipient_name', 'recipient_phone', 'state'])
  assert.match(errors.recipient_phone, /10-digit Indian mobile/)
  assert.match(errors.pincode, /6-digit pincode/)
  assert.match(errors.state, /state or union territory/)
})

test('lengths are counted after trimming, as the server counts them', () => {
  for (const [field, limit] of Object.entries(LIMITS)) {
    const fits = { ...good(), [field]: `  ${'a'.repeat(limit)}  ` }
    assert.equal(validateAddress(fits)[field], undefined, `${field} at ${limit}`)
    const over = { ...good(), [field]: 'a'.repeat(limit + 1) }
    assert.match(validateAddress(over)[field], new RegExp(`at most ${limit}`), `${field} over ${limit}`)
  }
})

test('the phone must be an Indian mobile', () => {
  assert.ok(validateAddress({ ...good(), recipient_phone: '5876543210' }).recipient_phone)
  assert.ok(validateAddress({ ...good(), recipient_phone: '98765' }).recipient_phone)
  assert.equal(validateAddress({ ...good(), recipient_phone: '098765 43210' }).recipient_phone, undefined)
})

test('the state must be one of the 36, spelt the stored way', () => {
  assert.ok(validateAddress({ ...good(), state: 'Orissa' }).state)
  assert.ok(validateAddress({ ...good(), state: 'tamil nadu' }).state)
  assert.equal(validateAddress({ ...good(), state: 'Odisha' }).state, undefined)
})

test('a pincode written with a space is fine, a short one is not', () => {
  assert.equal(validateAddress({ ...good(), pincode: '600 020' }).pincode, undefined)
  assert.ok(validateAddress({ ...good(), pincode: '60002' }).pincode)
  assert.ok(validateAddress({ ...good(), pincode: '000020' }).pincode)
})

test('a label the server would refuse is caught', () => {
  assert.ok(validateAddress({ ...good(), label: 'Mum' }).label)
  for (const label of LABELS) assert.equal(validateAddress({ ...good(), label }).label, undefined)
})

test('focus goes to the first problem in the order the form shows the fields', () => {
  assert.equal(firstInvalidField({ pincode: 'x', line1: 'x', city: 'x' }), 'line1')
  // The pincode sits before the city, so it is looked up before the state is chosen.
  assert.equal(firstInvalidField({ state: 'x', city: 'x', pincode: 'x' }), 'pincode')
  assert.equal(firstInvalidField({}), null)
})

/* ---------------- sending ---------------- */

test('the payload is trimmed, with the phone in full and the pincode as digits', () => {
  const payload = toPayload({ ...good(), recipient_name: ' Asha ', city: ' Chennai ', pincode: '600 020' })
  assert.equal(payload.recipient_name, 'Asha')
  assert.equal(payload.city, 'Chennai')
  assert.equal(payload.recipient_phone, '+919876543210')
  assert.equal(payload.pincode, '600020')
  // Only fields the server takes: it refuses anything else (extra="forbid").
  assert.deepEqual(Object.keys(payload).sort(), [...FIELD_ORDER].sort())
})

test('an edit sends only what changed', () => {
  const address = saved()
  const draft = { ...draftFromAddress(address), city: 'Chennai ', landmark: 'Near the temple' }
  assert.deepEqual(changedFields(address, toPayload(draft)), { landmark: 'Near the temple' })
})

test('an edit that changed nothing sends nothing', () => {
  const address = saved()
  assert.deepEqual(changedFields(address, toPayload(draftFromAddress(address))), {})
})

test('emptying an optional field is a change', () => {
  const address = saved()
  assert.deepEqual(changedFields(address, toPayload({ ...draftFromAddress(address), line2: '' })), { line2: '' })
})

/* ---------------- reading ---------------- */

test('a phone reads in two groups of five', () => {
  assert.equal(formatPhone('+919876543210'), '+91 98765 43210')
  assert.equal(formatPhone('9876543210'), '+91 98765 43210')
  assert.equal(formatPhone(''), '')
  assert.equal(formatPhone(null), '')
})

test('an address is laid out as a parcel label, skipping empty parts', () => {
  assert.deepEqual(addressLines(saved()), [
    'Flat 4B, Lake View Apartments',
    '12 Second Main Road, Adyar',
    'Landmark: Opposite the park',
    'Chennai, Tamil Nadu 600020',
  ])
  assert.deepEqual(addressLines(saved({ line2: '', landmark: '' })), [
    'Flat 4B, Lake View Apartments',
    'Chennai, Tamil Nadu 600020',
  ])
})

test('the one-line summary fits a small space', () => {
  assert.equal(
    addressSummary(saved()),
    'Flat 4B, Lake View Apartments, 12 Second Main Road, Adyar, Chennai 600020',
  )
  assert.equal(addressSummary(saved({ line2: '' })), 'Flat 4B, Lake View Apartments, Chennai 600020')
})

test('the default is the marked one, or the first, or none', () => {
  const a = saved({ id: 1, is_default: false })
  const b = saved({ id: 2, is_default: true })
  assert.equal(defaultAddress([a, b]).id, 2)
  assert.equal(defaultAddress([a]).id, 1)
  assert.equal(defaultAddress([]), null)
})

test('the tenth address is the last', () => {
  assert.equal(canAddAddress(0), true)
  assert.equal(canAddAddress(MAX_ADDRESSES - 1), true)
  assert.equal(canAddAddress(MAX_ADDRESSES), false)
})

/* ---------------- the pincode hint ---------------- */

const lookup = (likely, estimate = '1–3 working days') => ({
  pincode: '600020',
  valid: true,
  likely_states: likely,
  delivery: { region: 'near', estimate },
})

test('an empty state is filled with the likeliest one', () => {
  assert.equal(suggestedState('', lookup(['Tamil Nadu', 'Puducherry'])), 'Tamil Nadu')
})

test('a state the customer chose is never overwritten', () => {
  assert.equal(suggestedState('Karnataka', lookup(['Tamil Nadu'])), 'Karnataka')
})

test('no suggestion from an invalid pincode or one with no likely state', () => {
  assert.equal(suggestedState('', { valid: false, likely_states: [] }), '')
  assert.equal(suggestedState('', lookup([])), '')
  assert.equal(suggestedState('', null), '')
  // A name the form's list doesn't have is not put in its select.
  assert.equal(suggestedState('', lookup(['Atlantis'])), '')
})

test('the hint gives the delivery window and what was filled in', () => {
  assert.deepEqual(pincodeHint({ state: 'Tamil Nadu', lookup: lookup(['Tamil Nadu']), filled: 'Tamil Nadu' }), {
    estimate: '1–3 working days',
    filled: 'Tamil Nadu',
    mismatch: null,
  })
})

test('a state that does not match the pincode is a note, not a refusal', () => {
  const hint = pincodeHint({ state: 'Karnataka', lookup: lookup(['Tamil Nadu', 'Puducherry']) })
  assert.equal(hint.mismatch, 'Tamil Nadu')
  // and the address still passes the form's checks
  assert.deepEqual(validateAddress({ ...good(), state: 'Karnataka' }), {})
})

test('no mismatch note when the pincode names no state, or none is chosen', () => {
  assert.equal(pincodeHint({ state: 'Karnataka', lookup: lookup([]) }).mismatch, null)
  assert.equal(pincodeHint({ state: '', lookup: lookup(['Tamil Nadu']) }).mismatch, null)
  assert.equal(pincodeHint({ state: '', lookup: { valid: false } }), null)
})

/* ---------------- the server's own numbers ---------------- */

const schema = readServerFile('schemas/address.py')
const service = readServerFile('services/accounts/addresses.py')

test('the length limits are the server schema\'s', { skip: !schema && 'no backend here' }, () => {
  const body = schema.slice(schema.indexOf('class AddressCreate'), schema.indexOf('class AddressUpdate'))
  for (const [field, limit] of Object.entries(LIMITS)) {
    const match = new RegExp(`^\\s+${field}: Text\\((\\d+)`, 'm').exec(body)
    assert.ok(match, `${field} in AddressCreate`)
    assert.equal(Number(match[1]), limit, field)
  }
  const labels = /^Label = Literal\[(.*)\]$/m.exec(schema)[1]
  assert.deepEqual([...labels.matchAll(/"([^"]+)"/g)].map((m) => m[1]), [...LABELS])
})

test('the address limit is the server\'s', { skip: !service && 'no backend here' }, () => {
  assert.equal(Number(/^MAX_ADDRESSES = (\d+)$/m.exec(service)[1]), MAX_ADDRESSES)
})
