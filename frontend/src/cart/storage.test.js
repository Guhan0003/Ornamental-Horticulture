// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { MAX_ITEMS, MAX_QTY, addLine, setLineQty, snapshot } from './lines.js'
import { fakeStorage, plant } from './testkit.js'
import {
  CART_KEY,
  LEGACY_LIST_KEY,
  MAX_SAVED,
  SAVED_KEY,
  cartBox,
  parseCart,
  parseSaved,
  savedBox,
  serialiseCart,
} from './storage.js'

const birkin = plant('philodendron-birkin', { price_minor: 44900 })
const lily = plant('peace-lily', { price_minor: null })
const large = { id: 12, label: '8-inch pot', is_default: false, price_minor: 69900, availability: 'in_stock' }

/* ---------------- the cart ---------------- */

test('a saved cart comes back as it was, sizes and all', () => {
  const lines = setLineQty(addLine(addLine([], birkin), lily, large), 'philodendron-birkin', null, 3)
  assert.deepEqual(parseCart(serialiseCart(lines)), lines)
  assert.equal(JSON.parse(serialiseCart(lines)).v, 1)
})

test('My list, as older versions of the shop saved it, still reads', () => {
  const old = [{ ...snapshot(birkin), qty: 2 }].map(({ variant_id, size, ...rest }) => rest)
  const [line] = parseCart(JSON.stringify(old))
  assert.equal(line.slug, 'philodendron-birkin')
  assert.equal(line.qty, 2)
  assert.equal(line.variant_id, null)
  assert.equal(line.size, '')
})

test('anything that is not a saved cart reads as an empty one', () => {
  for (const text of ['', 'not json', 'null', '{}', '42', '"a string"', '{"v":1,"lines":"x"}', undefined, null]) {
    assert.deepEqual(parseCart(text), [], String(text))
  }
})

test('a newer version is read for its lines, if it has any', () => {
  const lines = addLine([], birkin)
  assert.deepEqual(parseCart(JSON.stringify({ v: 7, lines, more: true })), lines)
})

test('damaged entries are dropped and the rest kept; a line named twice counts once', () => {
  const saved = JSON.stringify([
    { ...snapshot(birkin), qty: 2 },
    null,
    'text',
    { slug: 42, name: 'Number slug' },
    { slug: 'no-name' },
    { slug: '', name: 'Empty slug' },
    { slug: 'Not A Slug!', name: 'Odd' },
    { ...snapshot(birkin), qty: 5 },
    { ...snapshot(birkin, large), qty: 1 },
  ])

  const lines = parseCart(saved)
  assert.deepEqual(lines.map((line) => [line.slug, line.variant_id, line.qty]), [
    ['philodendron-birkin', null, 2],
    ['philodendron-birkin', 12, 1],
  ])
})

test('odd values in a saved line are put right, not trusted', () => {
  const [line] = parseCart(
    JSON.stringify([
      { slug: 'x', name: 'X', qty: 99, price_minor: -5, currency: 'rupees', availability: 'maybe', image: 'no', variant_id: -3, size: 5 },
    ]),
  )
  assert.equal(line.qty, MAX_QTY)
  assert.equal(line.price_minor, null)
  assert.equal(line.currency, 'INR')
  assert.equal(line.availability, 'in_stock')
  assert.deepEqual(line.image, { url: '', background: '' })
  assert.equal(line.variant_id, null)
  assert.equal(line.size, '')
})

test('a saved cart longer than the limit is cut to it', () => {
  const many = Array.from({ length: MAX_ITEMS + 8 }, (_, n) => ({ ...snapshot(plant(`plant-${n}`)), qty: 1 }))
  assert.equal(parseCart(JSON.stringify(many)).length, MAX_ITEMS)
})

test('only what is stored is written: never the drawn fields', () => {
  const [line] = addLine([], birkin)
  const written = JSON.parse(serialiseCart([{ ...line, key: 'k', problems: [{}], pending: true }])).lines[0]
  assert.deepEqual(Object.keys(written).sort(), Object.keys(line).sort())
})

/* ---------------- the box ---------------- */

test('My list moves into the cart once, in the new shape, and the old entry goes', () => {
  const storage = fakeStorage({ [LEGACY_LIST_KEY]: JSON.stringify([{ ...snapshot(birkin), qty: 3 }]) })
  const box = cartBox(storage)

  const lines = box.read()

  assert.deepEqual(lines.map((line) => [line.slug, line.qty]), [['philodendron-birkin', 3]])
  assert.equal(storage.map.has(LEGACY_LIST_KEY), false)
  assert.deepEqual(JSON.parse(storage.map.get(CART_KEY)).lines.length, 1)
  assert.deepEqual(box.read(), lines, 'and reads the same afterwards')
})

test('the cart wins over a leftover My list', () => {
  const storage = fakeStorage({
    [CART_KEY]: serialiseCart(addLine([], lily)),
    [LEGACY_LIST_KEY]: JSON.stringify([{ ...snapshot(birkin), qty: 1 }]),
  })
  assert.deepEqual(cartBox(storage).read().map((line) => line.slug), ['peace-lily'])
})

test('My list is kept where it was if the new entry cannot be written', () => {
  const storage = fakeStorage({ [LEGACY_LIST_KEY]: JSON.stringify([{ ...snapshot(birkin), qty: 1 }]) }, { full: true })
  assert.equal(cartBox(storage).read().length, 1)
  assert.equal(storage.map.has(LEGACY_LIST_KEY), true)
})

test('storage that is switched off reads as empty and never throws', () => {
  const box = cartBox(fakeStorage({}, { broken: true }))
  assert.deepEqual(box.read(), [])
  assert.equal(box.write(addLine([], birkin)), false)
})

test('an empty cart removes its entry', () => {
  const storage = fakeStorage()
  const box = cartBox(storage)
  box.write(addLine([], birkin))
  assert.equal(storage.map.has(CART_KEY), true)
  box.write([])
  assert.equal(storage.map.has(CART_KEY), false)
})

/* ---------------- saved plants ---------------- */

test('saved plants come back as valid addresses, each once, newest first, up to the limit', () => {
  assert.deepEqual(parseSaved(JSON.stringify({ v: 1, slugs: ['b', 'a', 'b', 'Bad!', 4, 'c'] })), ['b', 'a', 'c'])
  for (const text of ['', 'x', '[]', '{}', null]) assert.deepEqual(parseSaved(text), [])

  const many = Array.from({ length: MAX_SAVED + 5 }, (_, n) => `plant-${n}`)
  assert.equal(parseSaved(JSON.stringify({ v: 1, slugs: many })).length, MAX_SAVED)
})

test('the saved box round-trips', () => {
  const storage = fakeStorage()
  const box = savedBox(storage)
  box.write(['peace-lily', 'zz-plant'])
  assert.deepEqual(JSON.parse(storage.map.get(SAVED_KEY)), { v: 1, slugs: ['peace-lily', 'zz-plant'] })
  assert.deepEqual(box.read(), ['peace-lily', 'zz-plant'])
})
