// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { cleanIndianMobile, isIndianMobile } from './phoneDigits.js'

test('typed and pasted numbers become ten digits', () => {
  for (const typed of ['98765 43210', '098765-43210', '+91 98765 43210', '919876543210']) {
    assert.equal(cleanIndianMobile(typed), '9876543210', typed)
  }
})

test('only numbers starting 6–9 are mobiles', () => {
  assert.equal(isIndianMobile('9876543210'), true)
  assert.equal(isIndianMobile('5876543210'), false)
  assert.equal(isIndianMobile('987654321'), false)
})
