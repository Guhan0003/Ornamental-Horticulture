// Run with `npm test`. PayU's form post and what the order page says on the way back.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { returnNotice } from './model.js'
import { clearPayuLeft, markPayuLeft, payuLeftAt, submitPayu } from './payu.js'

/** Just enough of a document to build and submit a form. */
function fakeDocument() {
  const made = []
  const element = (tag) => {
    const node = { tag, children: [], submitted: false }
    node.append = (child) => node.children.push(child)
    node.submit = () => {
      node.submitted = true
    }
    made.push(node)
    return node
  }
  return { made, createElement: element, body: element('body') }
}

test('PayU gets every signed field, exactly as the server sent it', () => {
  const doc = fakeDocument()
  const fields = { key: 'k', txnid: 'sw0123456789abcdef0123', amount: '399.00', hash: 'abc', udf1: '', phone: null }
  const form = submitPayu('https://test.payu.in/_payment', fields, doc)

  assert.equal(form.method, 'POST')
  assert.equal(form.action, 'https://test.payu.in/_payment')
  assert.equal(form.submitted, true)
  assert.ok(doc.body.children.includes(form))
  assert.deepEqual(
    form.children.map((input) => [input.type, input.name, input.value]),
    [
      ['hidden', 'key', 'k'],
      ['hidden', 'txnid', 'sw0123456789abcdef0123'],
      ['hidden', 'amount', '399.00'],
      ['hidden', 'hash', 'abc'],
      ['hidden', 'udf1', ''],
      ['hidden', 'phone', ''],
    ],
  )
})

test('leaving for PayU is remembered until the payment is settled', () => {
  const store = new Map()
  const sessionStorage = {
    setItem: (key, value) => store.set(key, value),
    getItem: (key) => (store.has(key) ? store.get(key) : null),
    removeItem: (key) => store.delete(key),
  }
  const previous = globalThis.sessionStorage
  globalThis.sessionStorage = sessionStorage
  try {
    assert.equal(payuLeftAt('order-1'), null)
    markPayuLeft('order-1')
    assert.ok(payuLeftAt('order-1') > 0)
    assert.equal(payuLeftAt('order-2'), null)
    clearPayuLeft('order-1')
    assert.equal(payuLeftAt('order-1'), null)
  } finally {
    globalThis.sessionStorage = previous
  }
})

test('back from PayU, the order page says how it went, from the order itself', () => {
  const order = { number: 'SW-261202-0001', status: 'placed', payment_status: 'paid' }
  assert.equal(returnNotice(order), 'Payment received · SW-261202-0001')
  assert.match(
    returnNotice({ ...order, status: 'awaiting_payment', payment_status: 'failed' }),
    /didn’t go through\. Nothing was charged/,
  )
  assert.match(returnNotice({ ...order, status: 'awaiting_payment', payment_status: 'pending' }), /haven’t had word/)
  assert.match(returnNotice({ ...order, status: 'cancelled', payment_status: 'paid' }), /we’ll refund it/)
  assert.match(returnNotice({ ...order, status: 'cancelled', payment_status: 'pending' }), /cancelled before/)
})
