import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  bulkPlan,
  bulkResultText,
  bulkText,
  stageOf,
  addressLines,
  buttonLabel,
  confirmText,
  dayBefore,
  dayLabel,
  detectNew,
  eventText,
  firstName,
  formatPhone,
  formatRupees,
  groupBoard,
  indiaDay,
  indiaTime,
  indiaWhen,
  noticeText,
  pickSummary,
  reviewMessage,
  searchTerm,
  stageTrack,
  telLink,
  toMs,
  todayInIndia,
  whatsappLink,
  whatsappMessage,
} from './board.js'

const order = (fields) => ({
  public_id: 'p1',
  number: 'SW-261203-0007',
  contact_name: 'Priya Sharma',
  contact_phone: '+919876543210',
  total_minor: 92800,
  item_count: 2,
  stage: 'paid',
  placed_at: '2026-12-03T05:00:00+00:00',
  ...fields,
})

test('a time without a zone is UTC, never the phone’s own time', () => {
  assert.equal(toMs('2026-12-03T05:00:00'), Date.UTC(2026, 11, 3, 5, 0))
  assert.equal(toMs('2026-12-03 05:00:00.123456'), Date.UTC(2026, 11, 3, 5, 0, 0, 123))
  assert.equal(toMs('2026-12-03T10:30:00+05:30'), Date.UTC(2026, 11, 3, 5, 0))
  assert.ok(Number.isNaN(toMs(null)))
})

test('days and times are India’s, across its midnight', () => {
  // 18:29 UTC is 23:59 in India; 18:31 UTC is a minute past midnight there.
  assert.equal(indiaDay('2026-12-01T18:29:00Z'), '2026-12-01')
  assert.equal(indiaDay('2026-12-01T18:31:00Z'), '2026-12-02')
  assert.equal(indiaTime('2026-12-01T18:29:00Z'), '11:59 pm')
  assert.equal(indiaTime('2026-12-01T18:31:00Z'), '12:01 am')
  assert.equal(indiaTime('2026-12-03T06:30:00Z'), '12:00 pm')
  assert.equal(indiaTime('2026-12-03T04:12:00Z'), '9:42 am')
  assert.equal(todayInIndia(Date.UTC(2026, 11, 2, 19, 0)), '2026-12-03')
  assert.equal(dayLabel('2026-12-03'), '3 Dec')
  assert.equal(indiaWhen('2026-12-03T10:12:00Z'), '3 Dec 2026, 3:42 pm')
  assert.equal(dayBefore('2026-12-01'), '2026-11-30')
  assert.equal(dayBefore('2027-01-01'), '2026-12-31')
})

test('rupees are written the Indian way, from whole paise', () => {
  assert.equal(formatRupees(92800), '₹928')
  assert.equal(formatRupees(10970000), '₹1,09,700')
  assert.equal(formatRupees(1234567890), '₹1,23,45,678.90')
  assert.equal(formatRupees(39950), '₹399.50')
  assert.equal(formatRupees(5), '₹0.05')
  assert.equal(formatRupees(0), '₹0')
  assert.equal(formatRupees(100000), '₹1,000')
  assert.equal(formatRupees(null), '')
  assert.equal(formatRupees(1.5), '')
})

test('the notice names the customer, the total and the plants', () => {
  assert.equal(noticeText(order()), 'New order · Priya Sharma · ₹928 · 2 plants')
  assert.equal(noticeText(order({ item_count: 1, total_minor: 39900 })), 'New order · Priya Sharma · ₹399 · 1 plant')
})

test('the button says the next stage, and there is none after delivery', () => {
  assert.equal(buttonLabel('confirmed'), 'Noted')
  assert.equal(buttonLabel('packed'), 'At nursery')
  assert.equal(buttonLabel('shipped'), 'Out from nursery')
  assert.equal(buttonLabel('delivered'), 'Delivered')
  assert.equal(buttonLabel(null), null)
})

test('the track marks what is done, where the order is, and what is to come', () => {
  assert.deepEqual(
    stageTrack('nursery').map((step) => [step.label, step.state]),
    [['Paid', 'done'], ['Noted', 'done'], ['At nursery', 'current'], ['Out from nursery', 'todo'], ['Delivered', 'todo']],
  )
  assert.deepEqual(stageTrack('paid').map((step) => step.state), ['current', 'todo', 'todo', 'todo', 'todo'])
  assert.deepEqual(stageTrack('delivered').map((step) => step.state), ['done', 'done', 'done', 'done', 'current'])
  assert.deepEqual(stageTrack('cancelled').map((step) => step.state), ['todo', 'todo', 'todo', 'todo', 'todo'])
})

test('unseen orders from earlier days stay at the top; today is newest first', () => {
  const today = [
    order({ public_id: 'a', placed_at: '2026-12-03T03:00:00Z' }),
    order({ public_id: 'b', placed_at: '2026-12-03T09:00:00Z', stage: 'noted' }),
  ]
  const unseen = [
    order({ public_id: 'a', placed_at: '2026-12-03T03:00:00Z' }),
    order({ public_id: 'old', placed_at: '2026-12-01T18:29:00Z' }),
    order({ public_id: 'older', placed_at: '2026-11-29T08:00:00Z' }),
    // Noted since the list was read: no longer unseen, so not kept at the top.
    order({ public_id: 'noted', placed_at: '2026-12-02T08:00:00Z', stage: 'noted' }),
  ]

  const board = groupBoard(today, unseen, '2026-12-03')

  assert.deepEqual(board.today.map((row) => row.public_id), ['b', 'a'])
  assert.deepEqual(board.stillUnseen.map((row) => row.public_id), ['old', 'older'])
})

test('new orders are announced once, never on the first look, never while unpaid', () => {
  const first = detectNew(new Set(), [order({ public_id: 'a' })], false)
  assert.deepEqual(first.fresh, [])

  const waiting = order({ public_id: 'w', stage: 'awaiting' })
  const second = detectNew(first.known, [order({ public_id: 'a' }), order({ public_id: 'b' }), waiting], true)
  assert.deepEqual(second.fresh.map((row) => row.public_id), ['b'])

  // Paid since: now it is news. And b is never news again.
  const third = detectNew(second.known, [order({ public_id: 'b' }), order({ public_id: 'w', stage: 'paid' })], true)
  assert.deepEqual(third.fresh.map((row) => row.public_id), ['w'])
  assert.deepEqual(detectNew(third.known, [order({ public_id: 'w' })], true).fresh, [])
})

test('the history says what happened in plain words', () => {
  assert.equal(eventText({ from_status: null, to_status: 'awaiting_payment', payment_status: 'pending' }), 'Order started, waiting for payment')
  assert.equal(eventText({ from_status: 'awaiting_payment', to_status: 'placed', payment_status: 'paid' }), 'Paid, order placed')
  assert.equal(eventText({ from_status: 'placed', to_status: 'placed', payment_status: 'paid' }), 'Payment received')
  assert.equal(eventText({ from_status: 'placed', to_status: 'confirmed', payment_status: 'paid' }), 'Noted')
  assert.equal(eventText({ from_status: 'confirmed', to_status: 'packed', payment_status: 'paid' }), 'At nursery')
  assert.equal(eventText({ from_status: 'packed', to_status: 'shipped', payment_status: 'paid' }), 'Out from nursery')
  assert.equal(eventText({ from_status: 'packed', to_status: 'cancelled', payment_status: 'paid' }), 'Cancelled')
})

test('a search starts at two characters', () => {
  assert.equal(searchTerm(' 9 '), '')
  assert.equal(searchTerm(' 98 '), '98')
  assert.equal(searchTerm(undefined), '')
})

test('the pick list heading counts plants and orders', () => {
  assert.equal(pickSummary({ total_plants: 8, total_orders: 4 }), '8 plants from 4 orders')
  assert.equal(pickSummary({ total_plants: 1, total_orders: 1 }), '1 plant from 1 order')
  assert.equal(pickSummary({ total_plants: 0, total_orders: 0 }), 'Nothing to pack')
  assert.equal(pickSummary(null), 'Nothing to pack')
})

test('the address leaves out blank lines', () => {
  assert.deepEqual(
    addressLines({ line1: '4B Lotus Apartments', line2: '', landmark: 'the temple', city: 'Chennai', district: 'Chennai', state: 'Tamil Nadu', pincode: '600017' }),
    ['4B Lotus Apartments', 'Near the temple', 'Chennai', 'Tamil Nadu 600017'],
  )
})

test('each button asks first, in plain words', () => {
  assert.deepEqual(confirmText(order(), 'confirmed'), {
    title: 'Mark SW-261203-0007 as noted?',
    detail: 'Priya Sharma · 2 plants',
    yes: 'Yes, noted',
    no: 'Not now',
  })
  assert.equal(confirmText(order(), 'packed').title, 'Has SW-261203-0007 reached the nursery?')
  assert.equal(confirmText(order(), 'shipped').title, 'Has SW-261203-0007 left the nursery?')
  assert.equal(confirmText(order(), 'delivered').title, 'Was SW-261203-0007 delivered?')
  assert.equal(confirmText(order(), 'delivered').yes, 'Yes, delivered')
  assert.equal(confirmText(order(), 'paid').detail, 'Priya Sharma · 2 plants · ₹928 collected by the shop')
  assert.match(confirmText(order(), 'cancelled').detail, /can’t be undone/)
})

test('the WhatsApp message fits the stage and greets by first name', () => {
  assert.equal(
    whatsappMessage(order()),
    'Hi Priya, thank you for your order SW-261203-0007 from StomatalWorld. We are getting your plants ready.',
  )
  assert.equal(whatsappMessage(order({ stage: 'noted' })), whatsappMessage(order()))
  assert.equal(
    whatsappMessage(order({ stage: 'nursery' })),
    'Hi Priya, the plants for your StomatalWorld order SW-261203-0007 are ready at our nursery.',
  )
  assert.equal(whatsappMessage(order({ stage: 'out' })), 'Hi Priya, your StomatalWorld order SW-261203-0007 is on its way to you.')
  assert.equal(
    whatsappMessage(order({ stage: 'delivered' })),
    'Hi Priya, your StomatalWorld order SW-261203-0007 has been delivered. We hope you love your plants!',
  )
  assert.equal(firstName('  '), 'there')
})

test('the WhatsApp link is the phone’s digits and the message, or nothing for a short phone', () => {
  const link = whatsappLink(order({ stage: 'out' }))
  assert.ok(link.startsWith('https://wa.me/919876543210?text='))
  assert.equal(
    decodeURIComponent(link.split('?text=')[1]),
    'Hi Priya, your StomatalWorld order SW-261203-0007 is on its way to you.',
  )
  assert.equal(whatsappLink(order({ contact_phone: '+91 98765' })), null)
  assert.equal(whatsappLink(order({ contact_phone: null })), null)
  assert.equal(telLink('+91 98765 43210'), 'tel:+919876543210')
})

test('an Indian phone is shown as India reads it, any other as stored', () => {
  assert.equal(formatPhone('+919876543210'), '98765 43210')
  assert.equal(formatPhone('+14155550123'), '+14155550123')
  assert.equal(formatPhone('+9198765'), '+9198765')
  assert.equal(formatPhone(null), '')
})

/* ---------------- going back, and Select ---------------- */

test('each status is named by its stage', () => {
  assert.equal(stageOf('placed'), 'Paid')
  assert.equal(stageOf('confirmed'), 'Noted')
  assert.equal(stageOf('packed'), 'At nursery')
  assert.equal(stageOf('shipped'), 'Out from nursery')
})

test('going back one step is asked in its own words', () => {
  const order = { number: 'SW-1', contact_name: 'Asha', item_count: 2, stage: 'nursery' }
  const text = confirmText(order, 'confirmed', { back: true })
  assert.equal(text.title, 'Move SW-1 back to Noted?')
  assert.equal(text.yes, 'Yes, back to Noted')
  assert.match(text.detail, /now At nursery/)
})

test('Select moves each order one step from where it is shown, and leaves the rest', () => {
  const rows = [
    { public_id: 'a', status: 'placed', stage: 'paid', shop_next: 'confirmed' },
    { public_id: 'b', status: 'confirmed', stage: 'noted', shop_next: 'packed' },
    { public_id: 'c', status: 'confirmed', stage: 'noted', shop_next: 'packed' },
    { public_id: 'd', status: 'delivered', stage: 'delivered', shop_next: null },
  ]
  const plan = bulkPlan(rows)
  assert.deepEqual(plan.moves, [
    { public_id: 'a', from_status: 'placed', to: 'confirmed' },
    { public_id: 'b', from_status: 'confirmed', to: 'packed' },
    { public_id: 'c', from_status: 'confirmed', to: 'packed' },
  ])
  assert.equal(plan.stuck, 1)
  const text = bulkText(plan)
  assert.equal(text.title, 'Move 3 orders one step forward?')
  assert.deepEqual(text.lines, [
    '1 order · Paid → Noted',
    '2 orders · Noted → At nursery',
    '1 order with no next step, left as they are',
  ])
})

test('after Select, what moved and why any was refused', () => {
  assert.deepEqual(
    bulkResultText({ moved: ['a', 'b'], refused: [{ public_id: 'c', number: 'SW-3', message: 'Changed meanwhile: it is now packed.' }] }),
    { head: 'Moved 2 orders one step forward.', refused: ['SW-3: Changed meanwhile: it is now packed.'] },
  )
  assert.equal(bulkResultText({ moved: [], refused: [] }).head, 'Nothing was moved.')
})

test('asking for a review on WhatsApp', () => {
  const order = { contact_name: 'Asha Raman', contact_phone: '+919876543210', public_id: 'abc', stage: 'delivered' }
  const message = reviewMessage(order, 'https://www.stomatalworld.app')
  assert.match(message, /^Hi Asha, how are your new plants/)
  assert.ok(message.endsWith('https://www.stomatalworld.app/orders/abc'))
  assert.equal(whatsappLink(order, message), `https://wa.me/919876543210?text=${encodeURIComponent(message)}`)
  // Left out, it is the stage's own message, as before.
  assert.match(decodeURIComponent(whatsappLink(order)), /has been delivered/)
})
