// Run with `npm test`. The order calls in account/accountApi.js.
import assert from 'node:assert/strict'
import { beforeEach, test } from 'node:test'
import * as api from '../account/accountApi.js'
import * as session from '../account/session.js'

const store = new Map()
globalThis.localStorage = {
  getItem: (key) => (store.has(key) ? store.get(key) : null),
  setItem: (key, value) => store.set(key, String(value)),
  removeItem: (key) => store.delete(key),
}

let calls = []
let replies = []
const json = (status, body) =>
  new Response(body === null ? null : JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
const reply = (...responses) => replies.push(...responses)

globalThis.fetch = async (url, init = {}) => {
  calls.push({ url: String(url), ...init, headers: init.headers || {} })
  const next = replies.shift()
  if (!next) throw new Error(`unexpected fetch ${url}`)
  return next
}

const path = (index = 0) => new URL(calls[index].url).pathname + new URL(calls[index].url).search
const body = (index = 0) => JSON.parse(calls[index].body)

beforeEach(() => {
  store.clear()
  calls = []
  replies = []
  session.resetForTests()
  api.resetForTests()
  session.setSignedIn({ access_token: 'tok', user: { public_id: 'p1', name: 'Asha' } })
})

test('the preview is asked for an address, or the default', async () => {
  reply(json(200, { ready: true }), json(200, { ready: true }))
  await api.checkoutPreview()
  await api.checkoutPreview(4)
  assert.equal(path(0), '/api/v1/account/checkout/preview')
  assert.equal(calls[0].method, 'POST')
  assert.deepEqual(body(0), { address_id: null })
  assert.deepEqual(body(1), { address_id: 4 })
  assert.equal(calls[0].headers.Authorization, 'Bearer tok')
  assert.equal(calls[0].credentials, 'omit')
})

test('placing an order sends the total seen, the attempt key and the note', async () => {
  reply(json(201, { public_id: 'abc', number: 'SW-261202-0001' }))
  const order = await api.placeOrder({ addressId: 4, expectedTotal: 39900, idempotencyKey: 'k-12345678', note: 'Gift' })
  assert.equal(order.number, 'SW-261202-0001')
  assert.equal(path(), '/api/v1/account/orders')
  assert.deepEqual(body(), { address_id: 4, expected_total_minor: 39900, idempotency_key: 'k-12345678', note: 'Gift' })
})

test('Buy now asks for its one plant, and the cart’s checkout is as before', async () => {
  reply(json(200, { ready: true }), json(201, { public_id: 'abc' }))
  const item = { slug: 'peace-lily', variant_id: null, quantity: 2 }
  await api.checkoutPreview(4, item)
  await api.placeOrder({ addressId: 4, expectedTotal: 79800, idempotencyKey: 'k-12345678', buyNow: item })
  assert.deepEqual(body(0), { address_id: 4, buy_now: item })
  assert.deepEqual(body(1), { address_id: 4, expected_total_minor: 79800, idempotency_key: 'k-12345678', note: '', buy_now: item })
})

test('a refusal keeps its code and the fields that come with it', async () => {
  const preview = { total_minor: 63800, lines: [] }
  reply(json(409, { detail: { code: 'price_changed', message: 'Prices have changed.', preview } }))
  await assert.rejects(
    api.placeOrder({ addressId: 4, expectedTotal: 59800, idempotencyKey: 'k-12345678' }),
    (error) =>
      error.status === 409 &&
      error.code === 'price_changed' &&
      error.message === 'Prices have changed.' &&
      error.detail.preview.total_minor === 63800,
  )
})

test('a plain refusal has no detail object', async () => {
  reply(json(404, { detail: 'Order not found' }))
  await assert.rejects(api.getOrder('nope'), (error) => error.status === 404 && error.detail === null && error.code === null)
})

test('orders are listed, then the next page by its cursor', async () => {
  reply(json(200, { items: [], next_cursor: 'c1' }), json(200, { items: [], next_cursor: null }))
  await api.listOrders()
  await api.listOrders('a/b=')
  assert.equal(path(0), '/api/v1/account/orders')
  assert.equal(path(1), '/api/v1/account/orders?cursor=a%2Fb%3D')
})

test('paying, the test buttons and cancelling go to the order’s own address', async () => {
  reply(
    json(200, { mode: 'simulated', payment_id: 'sim_order_x', amount_minor: 39900, currency: 'INR' }),
    json(200, { status: 'placed' }),
    json(200, { status: 'cancelled' }),
    json(200, { public_id: 'a b' }),
  )
  const payment = await api.startPayment('a b')
  await api.simulatePayment('a b', payment.payment_id, 'success')
  await api.cancelOrder('a b', 'Changed my mind')
  await api.getOrder('a b')

  assert.equal(path(0), '/api/v1/account/orders/a%20b/pay')
  assert.equal(path(1), '/api/v1/account/orders/a%20b/pay/simulate')
  assert.deepEqual(body(1), { payment_id: 'sim_order_x', outcome: 'success' })
  assert.equal(path(2), '/api/v1/account/orders/a%20b/cancel')
  assert.deepEqual(body(2), { reason: 'Changed my mind' })
  assert.equal(calls[3].method ?? 'GET', 'GET')
})

test('payment_closed comes back with its code, to start a new attempt', async () => {
  reply(json(409, { detail: { code: 'payment_closed', message: 'This payment attempt has ended.' } }))
  await assert.rejects(api.simulatePayment('abc', 'sim_order_x', 'success'), (error) => error.code === 'payment_closed')
})
