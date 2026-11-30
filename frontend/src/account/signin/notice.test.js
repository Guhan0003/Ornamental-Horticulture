// Run with `npm test`.
import assert from 'node:assert/strict'
import { afterEach, beforeEach, mock, test } from 'node:test'
import { NOTICE_MS, clearNotice, getNotice, showNotice, subscribe } from './notice.js'

beforeEach(() => mock.timers.enable({ apis: ['setTimeout'] }))
afterEach(() => {
  clearNotice()
  mock.timers.reset()
})

test('a notice shows, then goes by itself', () => {
  showNotice('Signed in as Asha.')
  assert.equal(getNotice(), 'Signed in as Asha.')
  mock.timers.tick(NOTICE_MS - 1)
  assert.equal(getNotice(), 'Signed in as Asha.')
  mock.timers.tick(1)
  assert.equal(getNotice(), '')
})

test('a newer notice replaces the old one and gets its full time', () => {
  showNotice('one')
  mock.timers.tick(NOTICE_MS - 100)
  showNotice('two')
  mock.timers.tick(200)
  assert.equal(getNotice(), 'two')
  mock.timers.tick(NOTICE_MS)
  assert.equal(getNotice(), '')
})

test('listeners hear every change', () => {
  const heard = []
  const stop = subscribe(() => heard.push(getNotice()))
  showNotice('hello')
  clearNotice()
  stop()
  showNotice('unheard')
  assert.deepEqual(heard, ['hello', ''])
})
