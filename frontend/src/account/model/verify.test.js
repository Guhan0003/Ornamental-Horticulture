// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  CODE_LENGTH,
  formatWait,
  isCompleteCode,
  secondsLeft,
  shownDestination,
  validateDestination,
  verifyErrorMessage,
  waitSeconds,
} from './verify.js'

/* ---------------- what was typed ---------------- */

test('an email is trimmed and lowercased, as the server stores it', () => {
  assert.deepEqual(validateDestination('email', '  Asha@Example.COM '), { value: 'asha@example.com', error: null })
})

test('an email that cannot be one is refused before asking the server', () => {
  for (const text of ['', '   ', 'asha', 'asha@', 'asha@example', 'as ha@example.com']) {
    assert.ok(validateDestination('email', text).error, JSON.stringify(text))
  }
  assert.ok(validateDestination('email', `${'a'.repeat(250)}@b.in`).error)
})

test('a phone becomes +91 and ten digits', () => {
  assert.deepEqual(validateDestination('phone', '98765 43210'), { value: '+919876543210', error: null })
  assert.deepEqual(validateDestination('phone', '09876543210'), { value: '+919876543210', error: null })
  assert.match(validateDestination('phone', '5876543210').error, /10-digit Indian mobile/)
  assert.match(validateDestination('phone', '').error, /10-digit Indian mobile/)
})

test('the one already on the account is not sent a code', () => {
  assert.match(validateDestination('email', 'ASHA@example.com', 'asha@example.com').error, /already the email/)
  assert.match(validateDestination('phone', '9876543210', '+919876543210').error, /already the number/)
  assert.equal(validateDestination('phone', '9876543211', '+919876543210').error, null)
})

/* ---------------- what the server said ---------------- */

test('a 409 says plainly that another account has it', () => {
  assert.equal(verifyErrorMessage({ status: 409, message: 'x' }, 'email'), 'That email is already on another account.')
  assert.equal(
    verifyErrorMessage({ status: 409, message: 'x' }, 'phone'),
    'That phone number is already on another account.',
  )
})

test('any other refusal uses the server\'s own sentence', () => {
  assert.equal(
    verifyErrorMessage({ status: 400, message: "That code isn't right, or it has expired. Ask for a new one." }, 'email'),
    "That code isn't right, or it has expired. Ask for a new one.",
  )
  assert.equal(verifyErrorMessage({}, 'email'), 'Something went wrong. Please try again.')
})

test('the wait comes from resend_after, or from Retry-After', () => {
  assert.equal(waitSeconds({ sent: { sent: true, resend_after: 60 } }), 60)
  assert.equal(waitSeconds({ error: { status: 429, retryAfter: 42.2 } }), 43)
  assert.equal(waitSeconds({ error: { status: 429, retryAfter: null } }), null)
  assert.equal(waitSeconds({ sent: { resend_after: 0 } }), null)
  assert.equal(waitSeconds(), null)
})

/* ---------------- the countdown ---------------- */

test('seconds left round up and stop at zero', () => {
  assert.equal(secondsLeft(10_000, 0), 10)
  assert.equal(secondsLeft(10_000, 9_001), 1)
  assert.equal(secondsLeft(10_000, 10_000), 0)
  assert.equal(secondsLeft(10_000, 20_000), 0)
})

test('a wait reads as minutes and seconds', () => {
  assert.equal(formatWait(45), '0:45')
  assert.equal(formatWait(60), '1:00')
  assert.equal(formatWait(125), '2:05')
  assert.equal(formatWait(-3), '0:00')
})

/* ---------------- the code ---------------- */

test('a code is complete at six digits and not before', () => {
  assert.equal(CODE_LENGTH, 6)
  assert.ok(isCompleteCode('123456'))
  assert.equal(isCompleteCode('12345'), false)
  assert.equal(isCompleteCode('12345a'), false)
  assert.equal(isCompleteCode(''), false)
})

test('the destination reads back the way it was typed', () => {
  assert.equal(shownDestination('phone', '+919876543210'), '+91 98765 43210')
  assert.equal(shownDestination('email', 'asha@example.com'), 'asha@example.com')
})
