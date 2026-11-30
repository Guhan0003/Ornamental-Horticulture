// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { accountLabel, displayName, initialOf, signedInNotice } from './names.js'

test('their own name comes first, then email, then phone', () => {
  assert.equal(displayName({ name: ' Asha ', email: 'a@b.co' }), 'Asha')
  assert.equal(displayName({ name: '', email: 'a@b.co', phone: '+919876543210' }), 'a@b.co')
  assert.equal(displayName({ name: '', email: null, phone: '+919876543210' }), '+91 98765 43210')
  assert.equal(displayName({ name: '', email: null, phone: null }), '')
  assert.equal(displayName(null), '')
})

test('the initial is one capital letter of the name or the email', () => {
  assert.equal(initialOf({ name: 'asha' }), 'A')
  assert.equal(initialOf({ name: '', email: 'ravi@example.com' }), 'R')
  assert.equal(initialOf({ name: '', email: null, phone: '+919876543210' }), '')
  assert.equal(initialOf(null), '')
})

test('a name in an Indian script keeps its vowel sign', () => {
  assert.equal(initialOf({ name: 'கீதா' }), 'கீ')
  assert.equal(initialOf({ name: 'श्रेया' }), 'श्रे')
})

test('the account button is named for a screen reader', () => {
  assert.equal(accountLabel({ name: 'Asha' }), 'Your account, Asha')
  assert.equal(accountLabel({ name: '', email: null, phone: null }), 'Your account')
})

test('the confirmation says who, and welcomes a new account', () => {
  assert.equal(signedInNotice({ name: 'Asha' }), 'Signed in as Asha.')
  assert.equal(signedInNotice({ name: 'Asha', is_new: true }), 'Welcome to StomatalWorld. Signed in as Asha.')
  assert.equal(signedInNotice({ name: '' }), 'Signed in.')
})
