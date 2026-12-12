// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  ATTEMPT_KEY,
  afterPlacing,
  attemptFingerprint,
  attemptKey,
  changedPrices,
  eventWords,
  firstBlockedSection,
  forgetAttempt,
  formatCountdown,
  formatIST,
  helpMessage,
  returnNotice,
  waitingForPayment,
  itemsLine,
  orderPaymentWords,
  parseServerTime,
  paymentWords,
  placeRefusal,
  orderHeadline,
  progressSteps,
  secondsUntil,
  statusWords,
} from './model.js'

const memory = () => {
  const map = new Map()
  return {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, String(value)),
    removeItem: (key) => map.delete(key),
    map,
  }
}

/* ---------------- times ---------------- */

test('a time without a zone is UTC, one with a zone is read as given', () => {
  assert.equal(parseServerTime('2026-12-02T05:12:00').toISOString(), '2026-12-02T05:12:00.000Z')
  assert.equal(parseServerTime('2026-12-02T05:12:00.123456').toISOString(), '2026-12-02T05:12:00.123Z')
  assert.equal(parseServerTime('2026-12-02T05:12:00+00:00').toISOString(), '2026-12-02T05:12:00.000Z')
  assert.equal(parseServerTime('2026-12-02T10:42:00+05:30').toISOString(), '2026-12-02T05:12:00.000Z')
  assert.equal(parseServerTime(null), null)
  assert.equal(parseServerTime('nonsense'), null)
})

test('times are shown in India, the way people write them', () => {
  assert.equal(formatIST('2026-12-02T05:12:00'), '2 Dec 2026, 10:42 am')
  assert.equal(formatIST('2026-12-02T05:12:00+00:00'), '2 Dec 2026, 10:42 am')
  // 18:31 UTC is past midnight in India: the next day.
  assert.equal(formatIST('2026-12-01T18:31:00Z'), '2 Dec 2026, 12:01 am')
  assert.equal(formatIST('2026-12-02T09:00:00Z'), '2 Dec 2026, 2:30 pm')
  assert.equal(formatIST(null), '')
})

test('the payment countdown counts to a deadline and stops at zero', () => {
  const now = Date.parse('2026-12-02T05:00:00Z')
  assert.equal(secondsUntil('2026-12-02T05:30:00', now), 1800)
  assert.equal(secondsUntil('2026-12-02T04:59:00', now), 0)
  assert.equal(secondsUntil(null, now), 0)
  assert.equal(formatCountdown(1800), '30:00')
  assert.equal(formatCountdown(65), '1:05')
  assert.equal(formatCountdown(-3), '0:00')
})

/* ---------------- words ---------------- */

test('statuses and payments in plain words', () => {
  assert.equal(statusWords('awaiting_payment'), 'Waiting for payment')
  assert.equal(statusWords('placed'), 'Ordered')
  assert.equal(statusWords('shipped'), 'Out for delivery')
  // The shop's own steps are still just "Ordered" to the customer.
  assert.equal(statusWords('confirmed'), 'Ordered')
  assert.equal(statusWords('packed'), 'Ordered')
  assert.equal(paymentWords('due'), 'Pay on confirmation')
  assert.equal(paymentWords('pending'), 'Waiting for payment')
  assert.equal(paymentWords('paid'), 'Paid')
  assert.equal(paymentWords('failed'), 'Payment failed')
  assert.equal(orderPaymentWords({ status: 'cancelled', payment_status: 'pending' }), 'Not paid')
  assert.equal(orderPaymentWords({ status: 'cancelled', payment_status: 'paid' }), 'Paid')
  assert.equal(orderPaymentWords({ status: 'placed', payment_status: 'due' }), 'Pay on confirmation')
})

test('the timeline names payment changes, not just statuses', () => {
  const events = [
    { status: 'awaiting_payment', payment_status: 'pending' },
    { status: 'awaiting_payment', payment_status: 'failed' },
    { status: 'awaiting_payment', payment_status: 'pending' },
    { status: 'placed', payment_status: 'paid' },
    { status: 'shipped', payment_status: 'paid' },
    { status: 'delivered', payment_status: 'paid' },
  ]
  assert.deepEqual(
    events.map((event, index) => eventWords(event, events[index - 1] ?? null)),
    [
      'Order started · Waiting for payment',
      'Payment failed',
      'Trying the payment again',
      'Payment received · Ordered',
      'Shipped · Out for delivery',
      'Delivered',
    ],
  )
  assert.equal(eventWords({ status: 'placed', payment_status: 'due' }, null), 'Ordered')
  const due = { status: 'placed', payment_status: 'due' }
  assert.equal(eventWords({ status: 'placed', payment_status: 'paid' }, due), 'Payment received')
})

test('the four steps: Ordered until it leaves the nursery, then Shipped and Out for delivery together', () => {
  const order = {
    status: 'placed',
    payment_status: 'paid',
    placed_at: 'p',
    confirmed_at: null,
    packed_at: null,
    shipped_at: null,
    delivered_at: null,
  }
  const view = (o) => progressSteps(o).map((s) => [s.key, s.label, s.done, s.current, s.at])
  assert.deepEqual(view(order), [
    ['ordered', 'Ordered', true, true, 'p'],
    ['shipped', 'Shipped', false, false, null],
    ['out', 'Out for delivery', false, false, null],
    ['delivered', 'Delivered', false, false, null],
  ])
  // Should a shop step ever reach the page, it lights nothing more.
  assert.deepEqual(view({ ...order, status: 'packed' }), view(order))

  const out = { ...order, status: 'shipped', shipped_at: 's' }
  assert.deepEqual(view(out), [
    ['ordered', 'Ordered', true, false, 'p'],
    ['shipped', 'Shipped', true, false, 's'],
    ['out', 'Out for delivery', true, true, 's'],
    ['delivered', 'Delivered', false, false, null],
  ])
  const delivered = { ...out, status: 'delivered', delivered_at: 'd' }
  assert.deepEqual(progressSteps(delivered).map((s) => [s.done, s.current, s.at]), [
    [true, false, 'p'], [true, false, 's'], [true, false, 's'], [true, true, 'd'],
  ])

  const cancelled = { ...order, status: 'cancelled', payment_status: 'refunded' }
  assert.deepEqual(progressSteps(cancelled).map((s) => [s.done, s.current]), [
    [true, false], [false, false], [false, false], [false, false],
  ])
  // Cancelled while it waited for its payment: it was never placed.
  const unpaid = { ...cancelled, payment_status: 'pending' }
  assert.ok(progressSteps(unpaid).every((s) => !s.done))
  assert.ok(progressSteps({ ...order, status: 'awaiting_payment', payment_status: 'pending' }).every((s) => !s.done))
})

test('a list row names its first plant and how many more', () => {
  assert.equal(itemsLine({ first_item_name: 'Peace Lily', more_count: 0 }), 'Peace Lily')
  assert.equal(itemsLine({ first_item_name: 'Peace Lily', more_count: 2 }), 'Peace Lily and 2 more')
})

test('the help message carries the order number', () => {
  assert.equal(helpMessage({ number: 'SW-261202-0007' }), 'Hi! I need help with my order SW-261202-0007.')
})

/* ---------------- one attempt, one key ---------------- */

const preview = (price = 39900, quantity = 1) => ({
  total_minor: price * quantity,
  lines: [{ variant_id: 7, quantity, unit_price_minor: price }],
})

test('the same attempt keeps its key, across a reload', () => {
  const storage = memory()
  let made = 0
  const make = () => `key-${(made += 1)}`

  const first = attemptKey(storage, attemptFingerprint(preview(), 3), make)
  const again = attemptKey(storage, attemptFingerprint(preview(), 3), make)

  assert.equal(first, 'key-1')
  assert.equal(again, 'key-1')
  assert.ok(storage.map.has(ATTEMPT_KEY))
})

test('a different cart, price or address is a new attempt', () => {
  const storage = memory()
  let made = 0
  const make = () => `key-${(made += 1)}`
  const keys = [
    attemptKey(storage, attemptFingerprint(preview(), 3), make),
    attemptKey(storage, attemptFingerprint(preview(41900), 3), make),
    attemptKey(storage, attemptFingerprint(preview(41900, 2), 3), make),
    attemptKey(storage, attemptFingerprint(preview(41900, 2), 4), make),
  ]
  assert.deepEqual(keys, ['key-1', 'key-2', 'key-3', 'key-4'])
})

test('a placed order forgets its attempt; storage that fails still gives a key', () => {
  const storage = memory()
  attemptKey(storage, 'f', () => 'k1')
  forgetAttempt(storage)
  assert.equal(attemptKey(storage, 'f', () => 'k2'), 'k2')

  const broken = {
    getItem() {
      throw new Error('blocked')
    },
    setItem() {
      throw new Error('blocked')
    },
    removeItem() {
      throw new Error('blocked')
    },
  }
  assert.equal(attemptKey(broken, 'f', () => 'k3'), 'k3')
  assert.equal(attemptKey(null, 'f', () => 'k4'), 'k4')
  forgetAttempt(broken)
  storage.setItem(ATTEMPT_KEY, '{not json')
  assert.equal(attemptKey(storage, 'f', () => 'k5'), 'k5')
})

test('a real key is a UUID when the browser can make one', () => {
  const key = attemptKey(memory(), 'f')
  assert.match(key, /^[A-Za-z0-9_-]{8,64}$/)
})

/* ---------------- refusals ---------------- */

const refusal = (code, detail = {}, status = 409) =>
  Object.assign(new Error(detail.message ?? 'No.'), { status, code, detail: { code, ...detail } })

test('each refusal from placing an order says what the page does', () => {
  const fresh = { total_minor: 63800 }
  assert.deepEqual(placeRefusal(refusal('price_changed', { preview: fresh })), {
    kind: 'price_changed', preview: fresh, message: 'No.',
  })
  assert.equal(placeRefusal(refusal('cart_problems', { preview: fresh, lines: [] })).kind, 'cart_problems')
  assert.equal(placeRefusal(refusal('cart_problems', { preview: fresh })).preview, fresh)
  assert.equal(placeRefusal(refusal('cart_empty')).kind, 'cart_empty')
  assert.equal(placeRefusal(refusal('phone_required')).kind, 'contact')
  assert.equal(placeRefusal(refusal('email_required')).kind, 'contact')
  assert.equal(placeRefusal(refusal('not_ready_to_order', { missing: ['name', 'address'] })).kind, 'name')
  assert.equal(placeRefusal(refusal('not_ready_to_order', { missing: ['address'] })).kind, 'address')
  assert.equal(placeRefusal(Object.assign(new Error('Address not found'), { status: 404, code: null })).kind, 'address_gone')
  assert.deepEqual(placeRefusal(Object.assign(new Error('Server down'), { status: 500 })), {
    kind: 'error', message: 'Server down',
  })
})

test('the first section a blocker sends the customer to', () => {
  assert.equal(firstBlockedSection(['phone_required', 'address_required']), 'contact')
  assert.equal(firstBlockedSection(['email_required']), 'contact')
  assert.equal(firstBlockedSection(['name_required']), 'name')
  assert.equal(firstBlockedSection(['cart_problems']), 'review')
  assert.equal(firstBlockedSection([]), null)
})

test('after placing: pay for it, or see it', () => {
  assert.equal(afterPlacing({ public_id: 'abc', status: 'awaiting_payment', can_pay: true }), '/orders/abc/pay')
  assert.equal(afterPlacing({ public_id: 'abc', status: 'placed', can_pay: false }), '/orders/abc')
})

test('the lines whose price changed', () => {
  const before = { lines: [{ variant_id: 1, unit_price_minor: 100 }, { variant_id: 2, unit_price_minor: 200 }] }
  const after = { lines: [{ variant_id: 1, unit_price_minor: 100 }, { variant_id: 2, unit_price_minor: 250 }] }
  assert.deepEqual(changedPrices(before, after).map((line) => line.variant_id), [2])
})

test('the line under the heading follows where the order is', () => {
  assert.equal(orderHeadline({ status: 'placed', payment_status: 'paid' }), 'We’ve got your order and are getting your plants ready.')
  assert.equal(orderHeadline({ status: 'shipped', payment_status: 'paid' }), 'Your plants are on their way to you.')
  assert.equal(orderHeadline({ status: 'delivered', payment_status: 'paid' }), 'Delivered. Enjoy your plants!')
  assert.equal(orderHeadline({ status: 'cancelled', payment_status: 'refunded' }), 'This order was cancelled.')
})

test('after PayU, the page keeps looking only while a payment may still land', () => {
  assert.equal(waitingForPayment({ status: 'awaiting_payment', payment_status: 'pending' }), true)
  assert.equal(waitingForPayment({ status: 'awaiting_payment', payment_status: 'failed' }), false)
  assert.equal(waitingForPayment({ status: 'placed', payment_status: 'paid' }), false)
  assert.equal(waitingForPayment({ status: 'cancelled', payment_status: 'pending' }), false)
  assert.match(returnNotice({ status: 'placed', payment_status: 'paid', number: 'SW-1' }), /Payment received/)
})

test('Buy now’s plant gone from the shop is said, and is not a lost address', () => {
  const gone = refusal('plant_unavailable')
  gone.status = 404
  assert.deepEqual(placeRefusal(gone), { kind: 'error', message: 'No.' })
})
