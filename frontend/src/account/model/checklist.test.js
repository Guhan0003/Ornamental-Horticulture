// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  FIRST_ADDRESS_HREF,
  SECTION_IDS,
  STEPS,
  checklist,
  contactChannel,
  contactForHash,
  isSameSection,
} from './checklist.js'
import { readServerFile } from './serverSource.js'

const profile = (missing) => ({ ready_to_order: missing.length === 0, missing })

test('no checklist once everything is in place', () => {
  assert.equal(checklist(profile([])), null)
  assert.equal(checklist(null), null)
})

test('the ready flag wins even if a stale list says otherwise', () => {
  assert.equal(checklist({ ready_to_order: true, missing: ['name'] }), null)
})

test('the items follow the server\'s order, each saying why and where', () => {
  const list = checklist(profile(['email', 'phone', 'address']))
  assert.deepEqual(
    list.items.map((item) => item.key),
    ['email', 'phone', 'address'],
  )
  for (const item of list.items) {
    assert.ok(item.title, item.key)
    assert.ok(item.why, item.key)
    assert.ok(item.href, item.key)
  }
  assert.equal(list.done, 1)
  assert.equal(list.total, 4)
})

test('name, email and phone link to their sections; the address to the form, and back', () => {
  const { items } = checklist(profile(['name', 'email', 'phone', 'address']))
  const href = Object.fromEntries(items.map((item) => [item.key, item.href]))
  assert.equal(href.name, `#${SECTION_IDS.name}`)
  assert.equal(href.email, `#${SECTION_IDS.email}`)
  assert.equal(href.phone, `#${SECTION_IDS.phone}`)
  assert.equal(href.address, FIRST_ADDRESS_HREF)
  assert.equal(FIRST_ADDRESS_HREF, '/account/addresses/new?next=%2Faccount')
  assert.ok(isSameSection(href.email))
  assert.equal(isSameSection(href.address), false)
})

test('a verified mobile is asked for as needed to order', () => {
  const [phone] = checklist(profile(['phone'])).items
  assert.equal(phone.title, 'Add and verify your mobile number')
  assert.match(phone.why, /Needed to place an order/)
})

test('the email and phone items open their own add-and-verify box', () => {
  assert.equal(contactChannel('phone'), 'phone')
  assert.equal(contactChannel('email'), 'email')
  assert.equal(contactChannel('address'), null)
  assert.equal(contactChannel('name'), null)
  assert.equal(contactForHash(`#${SECTION_IDS.phone}`), 'phone')
  assert.equal(contactForHash(SECTION_IDS.email), 'email')
  assert.equal(contactForHash('#account-name'), null)
  assert.equal(contactForHash(''), null)
})

test('a gap the page has no words for is left out, and repeats are dropped', () => {
  const list = checklist({ ready_to_order: false, missing: ['email', 'shoe_size', 'email'] })
  assert.deepEqual(list.items.map((item) => item.key), ['email'])
})

test('not ready, but nothing nameable: no empty checklist', () => {
  assert.equal(checklist({ ready_to_order: false, missing: ['shoe_size'] }), null)
  assert.equal(checklist({ ready_to_order: false }), null)
})

const schema = readServerFile('schemas/account_profile.py')

test('the steps are the ones the server can name', { skip: !schema && 'no backend here' }, () => {
  const literal = /^Missing = Literal\[(.*)\]$/m.exec(schema)[1]
  assert.deepEqual([...literal.matchAll(/"([^"]+)"/g)].map((m) => m[1]), [...STEPS])
})
