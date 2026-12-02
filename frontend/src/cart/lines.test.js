// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  MAX_ITEMS,
  MAX_QTY,
  addLine,
  addRefusal,
  guestView,
  hasLine,
  lineKey,
  refreshLines,
  removeLine,
  serverLine,
  serverView,
  setLineQty,
  snapshot,
  toMergeItem,
  totals,
} from './lines.js'
import { plant, serverCart } from './testkit.js'

const birkin = plant('philodendron-birkin', { price_minor: 44900 })
const pothos = plant('neon-pothos')
const lily = plant('peace-lily', { price_minor: null })
const large = { id: 12, label: '8-inch pot', is_default: false, price_minor: 69900, price_note: '', availability: 'in_stock' }
const small = { id: 11, label: '6-inch pot', is_default: true, price_minor: 44900, price_note: '', availability: 'in_stock' }

const cart = (...plants) => plants.reduce((lines, p) => addLine(lines, p), [])

/* ---------------- adding, changing, removing ---------------- */

test('a plant goes in once, with one of it', () => {
  const lines = cart(birkin)
  assert.equal(lines.length, 1)
  assert.equal(lines[0].qty, 1)
  assert.equal(lines[0].name, 'Philodendron Birkin')
  assert.equal(lines[0].variant_id, null)
  assert.ok(hasLine(lines, 'philodendron-birkin'))
})

test('adding the same plant again changes nothing, and says why', () => {
  const once = cart(birkin)
  assert.equal(addLine(once, birkin), once)
  assert.equal(addRefusal(once, birkin), 'present')
})

test('a sold-out plant, or a sold-out size, cannot be added', () => {
  assert.equal(addRefusal([], plant('rare-one', { availability: 'sold_out' })), 'sold_out')
  assert.equal(addRefusal([], birkin, { ...large, availability: 'sold_out' }), 'sold_out')
  assert.deepEqual(addLine([], plant('rare-one', { availability: 'sold_out' })), [])
})

test('the cart stops at fifteen plants', () => {
  let lines = []
  for (let n = 0; n < MAX_ITEMS + 5; n += 1) lines = addLine(lines, plant(`plant-${n}`))
  assert.equal(lines.length, MAX_ITEMS)
  assert.equal(addRefusal(lines, plant('one-more')), 'full')
})

test('two sizes of one plant are two lines; the default size is the plant itself', () => {
  const lines = addLine(addLine(cart(birkin), birkin, large), birkin, small)

  assert.deepEqual(
    lines.map((line) => [line.variant_id, line.size, line.price_minor]),
    [
      [null, '', 44900],
      [12, '8-inch pot', 69900],
    ],
    'the default size chosen in a picker is the line the card made',
  )
  assert.ok(hasLine(lines, 'philodendron-birkin', 12))
  assert.equal(lineKey('philodendron-birkin', 12), 'philodendron-birkin:12')
  assert.equal(lineKey('philodendron-birkin'), 'philodendron-birkin:default')
})

test('what a line remembers is small: no photo placeholder, no long text', () => {
  const kept = snapshot(birkin)
  assert.deepEqual(Object.keys(kept.image).sort(), ['background', 'url'])
  assert.ok(JSON.stringify(kept).length < 400)
})

test('changing a cart never changes the one it was given', () => {
  const before = cart(birkin, pothos)
  const frozen = JSON.stringify(before)
  removeLine(before, 'neon-pothos')
  setLineQty(before, 'philodendron-birkin', null, 4)
  addLine(before, lily)
  assert.equal(JSON.stringify(before), frozen)
})

test('a line comes out, and only that size of it', () => {
  const lines = addLine(cart(birkin, pothos), birkin, large)
  assert.deepEqual(
    removeLine(lines, 'philodendron-birkin').map((line) => line.key ?? lineKey(line.slug, line.variant_id)),
    ['neon-pothos:default', 'philodendron-birkin:12'],
  )
  assert.equal(removeLine(lines, 'not-there'), lines)
})

test('the quantity stays between one and nine', () => {
  const lines = cart(birkin)
  const qty = (n) => setLineQty(lines, 'philodendron-birkin', null, n)[0].qty
  assert.equal(qty(3), 3)
  assert.equal(qty(0), 1)
  assert.equal(qty(-4), 1)
  assert.equal(qty(500), MAX_QTY)
  assert.equal(qty('lots'), 1)
  assert.equal(setLineQty(lines, 'philodendron-birkin', null, 1), lines, 'no change, same list')
})

/* ---------------- keeping up with the shop ---------------- */

test('opening the cart brings prices and stock up to date, and keeps the quantities', () => {
  const lines = setLineQty(cart(birkin, pothos), 'philodendron-birkin', null, 2)
  const fresh = refreshLines(lines, [{ ...birkin, price_minor: 49900 }, { ...pothos, availability: 'sold_out' }])

  assert.equal(fresh[0].price_minor, 49900)
  assert.equal(fresh[0].qty, 2)
  assert.equal(fresh[1].availability, 'sold_out')
})

test('a size keeps its own price: the catalogue only knows the default', () => {
  const lines = addLine([], birkin, large)
  const [line] = refreshLines(lines, [{ ...birkin, price_minor: 1, common_name: 'Birkin' }])
  assert.equal(line.price_minor, 69900)
  assert.equal(line.name, 'Birkin')
})

test('a plant taken off the site drops out', () => {
  assert.deepEqual(refreshLines(cart(birkin, pothos), [birkin]).map((line) => line.slug), ['philodendron-birkin'])
})

test('an empty answer from the shop is a bad connection, not a closed shop', () => {
  const lines = cart(birkin, pothos)
  assert.equal(refreshLines(lines, []), lines)
  assert.equal(refreshLines(lines, null), lines)
})

/* ---------------- problems ---------------- */

test('a guest line says what keeps it from being ordered, with the server’s codes', () => {
  const [sold, ask, fine] = [
    guestView({ ...snapshot(pothos), availability: 'sold_out', qty: 1 }),
    guestView({ ...snapshot(lily), qty: 1 }),
    guestView({ ...snapshot(birkin), qty: 1 }),
  ]
  assert.deepEqual(sold.problems.map((p) => p.code), ['sold_out'])
  assert.match(sold.problems[0].message, /^Sold out\./)
  assert.deepEqual(ask.problems.map((p) => p.code), ['price_on_request'])
  assert.deepEqual(fine.problems, [])
  assert.equal(fine.key, 'philodendron-birkin:default')
})

/* ---------------- the server's cart ---------------- */

test('the server’s lines are drawn like a phone’s, the default keyed the same way', () => {
  const limited = { code: 'limited_stock', message: 'Only 2 left. Lower the quantity to 2 to order it.', available: 2 }
  const lines = serverView(
    serverCart(['peace-lily', 4, 3, { problems: [limited] }], ['peace-lily', 5, 1, { label: 'Large', is_default: false, price: 59900 }]),
  )

  assert.deepEqual(
    lines.map((line) => [line.key, line.variant_id, line.server_id, line.qty, line.size, line.price_minor]),
    [
      ['peace-lily:default', null, 4, 3, '', 29900],
      ['peace-lily:5', 5, 5, 1, 'Large', 59900],
    ],
  )
  assert.deepEqual(lines[0].problems, [limited])
  assert.equal(lines[0].max_qty, MAX_QTY, 'not counted: up to nine')

  const counted = serverCart(['zz-plant', 9, 1])
  counted.lines[0].stock_quantity = 2
  assert.equal(serverView(counted)[0].max_qty, 2, 'counted: no more than the shop has')
  assert.equal(serverLine(serverCart(['peace-lily', 4, 1]), 'peace-lily').server_id, 4)
  assert.equal(serverLine(serverCart(['peace-lily', 4, 1]), 'zz-plant'), null)
})

test('a phone’s line goes to the merge as the plant, its size and how many', () => {
  const [line] = setLineQty(addLine([], birkin, large), 'philodendron-birkin', 12, 3)
  assert.deepEqual(toMergeItem(line), { slug: 'philodendron-birkin', variant_id: 12, quantity: 3 })
  assert.deepEqual(toMergeItem(cart(pothos)[0]), { slug: 'neon-pothos', variant_id: null, quantity: 1 })
})

/* ---------------- the numbers ---------------- */

test('the total counts every piece, and says how many plants have no price', () => {
  const sum = totals(setLineQty(cart(birkin, pothos, lily), 'philodendron-birkin', null, 2))
  assert.equal(sum.total, 44900 * 2 + 29900)
  assert.deepEqual([sum.priced, sum.unpriced, sum.plants, sum.pieces], [2, 1, 3, 4])
})

test('a sold-out plant stays in the cart but is not counted', () => {
  const sum = totals([...cart(birkin), { ...snapshot(pothos), availability: 'sold_out', qty: 3 }])
  assert.deepEqual([sum.total, sum.plants, sum.soldOut], [44900, 1, 1])
})

/* ---------------- ordering here ---------------- */

test('"Order here" waits for a price, and has nothing to do when all is sold out', async () => {
  const { orderHereState } = await import('./lines.js')
  const line = (fields) => ({ slug: 'a', price_minor: 39900, availability: 'in_stock', qty: 1, ...fields })
  assert.equal(orderHereState([line()]), 'ready')
  assert.equal(orderHereState([line(), line({ slug: 'b', availability: 'sold_out' })]), 'ready')
  assert.equal(orderHereState([line(), line({ slug: 'b', price_minor: null })]), 'on_request')
  assert.equal(orderHereState([line({ availability: 'sold_out' })]), 'nothing')
  assert.equal(orderHereState([]), 'nothing')
})
