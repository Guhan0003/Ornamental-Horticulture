// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { wrapTarget } from './focus.js'

const [close, input, send] = ['close', 'input', 'send']
const items = [close, input, send]

test('Tab in the middle moves as usual', () => {
  assert.equal(wrapTarget(items, input, false), null)
  assert.equal(wrapTarget(items, input, true), null)
})

test('Tab from the last goes to the first, Shift+Tab from the first to the last', () => {
  assert.equal(wrapTarget(items, send, false), close)
  assert.equal(wrapTarget(items, close, true), send)
})

test('focus on the dialog itself goes to an end', () => {
  assert.equal(wrapTarget(items, 'dialog', false), close)
  assert.equal(wrapTarget(items, 'dialog', true), send)
})

test('nothing focusable: leave it be', () => {
  assert.equal(wrapTarget([], 'dialog', false), null)
})

test('a single control keeps the focus', () => {
  assert.equal(wrapTarget([close], close, false), close)
  assert.equal(wrapTarget([close], close, true), close)
})
