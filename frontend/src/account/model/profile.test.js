// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  DELETE_WORD,
  NAME_MAX,
  contactStatus,
  displayName,
  isDeleteConfirmed,
  signedInAs,
  validateName,
  verifyPrefill,
} from './profile.js'

test('the heading is the name, or a neutral one', () => {
  assert.equal(displayName({ name: 'Asha' }), 'Asha')
  assert.equal(displayName({ name: '   ' }), 'Your account')
  assert.equal(displayName(null), 'Your account')
})

test('a name is trimmed, then 1 to 120 characters', () => {
  assert.deepEqual(validateName('  Asha Raman '), { value: 'Asha Raman', error: null })
  assert.match(validateName('   ').error, /Enter your name/)
  assert.equal(validateName('a'.repeat(NAME_MAX)).error, null)
  assert.match(validateName('a'.repeat(NAME_MAX + 1)).error, /at most 120/)
  assert.match(validateName(undefined).error, /Enter your name/)
})

test('no email yet: Add', () => {
  assert.deepEqual(contactStatus({ email: null, email_verified: false }, 'email'), {
    value: null,
    shown: null,
    verified: false,
    action: 'Add',
  })
})

test('a proved email: Verified, and Change', () => {
  const status = contactStatus({ email: 'asha@example.com', email_verified: true }, 'email')
  assert.equal(status.verified, true)
  assert.equal(status.action, 'Change')
  assert.equal(status.shown, 'asha@example.com')
})

test('a phone on the account but not proved: Verify', () => {
  const status = contactStatus({ phone: '+919876543210', phone_verified: false }, 'phone')
  assert.equal(status.verified, false)
  assert.equal(status.action, 'Verify')
  assert.equal(status.shown, '+91 98765 43210')
})

test('a verified flag without a value is not believed', () => {
  assert.equal(contactStatus({ phone: null, phone_verified: true }, 'phone').verified, false)
})

test('signed in as: the email first, else the phone', () => {
  assert.equal(signedInAs({ email: 'a@b.in', phone: '+919876543210' }), 'a@b.in')
  assert.equal(signedInAs({ email: null, phone: '+919876543210' }), '+91 98765 43210')
  assert.equal(signedInAs({}), null)
})

test('deleting needs the exact word', () => {
  assert.equal(DELETE_WORD, 'DELETE')
  assert.ok(isDeleteConfirmed('DELETE'))
  assert.ok(isDeleteConfirmed(' DELETE '))
  assert.equal(isDeleteConfirmed('delete'), false)
  assert.equal(isDeleteConfirmed('DELET'), false)
  assert.equal(isDeleteConfirmed(''), false)
  assert.equal(isDeleteConfirmed(null), false)
})

test('the verify box starts with an unproved value, and is empty otherwise', () => {
  const unproved = contactStatus({ phone: '+919876543210', phone_verified: false }, 'phone')
  assert.equal(verifyPrefill(unproved, 'phone'), '9876543210')
  const email = contactStatus({ email: 'a@b.in', email_verified: false }, 'email')
  assert.equal(verifyPrefill(email, 'email'), 'a@b.in')
  assert.equal(verifyPrefill(contactStatus({ email: 'a@b.in', email_verified: true }, 'email'), 'email'), '')
  assert.equal(verifyPrefill(contactStatus({ email: null }, 'email'), 'email'), '')
})
