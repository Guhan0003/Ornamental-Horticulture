/**
 * The order link is read in two places, and they must read it the same way.
 *
 * A customer's "My list" message ends with one link, /order?p=slug.qty,slug.
 * Two different programs then read it:
 *
 *   - this one, when a person opens the page (frontend/src/lib/list.js), and
 *   - server/share.js, when WhatsApp fetches the link to build its preview card.
 *
 * They are separate files because they run in separate worlds: the shop is an
 * ES module bundled by Vite, and the link-preview functions in api/ are
 * CommonJS run by Vercel. So the reading is written twice, with a "keep in step
 * with…" comment on each, which is a promise and not a mechanism.
 *
 * This is the mechanism. Both readers are run over the same inputs — the honest
 * ones, the adversarial ones, and the edges of the caps — and must agree
 * exactly. If one is ever changed on its own, this fails, rather than the shop
 * quietly showing a card that describes a different order from the page it
 * links to.
 */
import test from 'node:test'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'

import { MAX_ITEMS, MAX_QTY, orderUrl, parseOrder as parseInTheShop } from './list.js'

// server/share.js is CommonJS, so it is loaded the way Vercel loads it.
const require = createRequire(import.meta.url)
const share = require('../../../server/share.js')
const parseForTheCard = share.parseOrder

/**
 * Every shape a link has taken or could take. The adversarial ones matter most:
 * the link arrives from a chat message, so anything at all can be in it.
 */
const LINKS = [
  // ordinary
  'philodendron-birkin.2,neon-pothos',
  'peace-lily',
  'a-plant,b-plant,c-plant',
  'philodendron-pink-princess.9',
  // quantities at and past the edges
  'a-plant.1',
  'a-plant.9',
  'a-plant.10',
  'a-plant.0',
  'a-plant.-3',
  'a-plant.99',
  'a-plant.x',
  'a-plant.',
  'a-plant.2.3',
  'a-plant.1e3',
  'a-plant.0.5',
  'a-plant. 2',
  // the same plant twice
  'a-plant,a-plant',
  'a-plant.2,a-plant.5',
  // addresses that are not addresses
  '../etc/passwd',
  '<script>alert(1)</script>',
  'with space',
  'UPPERCASE-PLANT',
  'Mixed-Case',
  'trailing-hyphen-',
  '-leading-hyphen',
  'double--hyphen',
  'under_score',
  'a',
  '1',
  '%2e%2e',
  'a-plant;b-plant',
  // emptiness
  '',
  ',',
  ',,,',
  ' , , ',
  '   ',
  // whitespace around real ones
  ' a-plant , b-plant.3 ',
  '\ta-plant\n',
  // mixtures of good and bad
  'peace-lily,../etc,neon-pothos,with space,zz-plant.4',
  'a.b.c,d-plant',
  // the cap
  Array.from({ length: 40 }, (_, n) => `plant-${n}`).join(','),
  Array.from({ length: 15 }, (_, n) => `plant-${n}`).join(','),
  Array.from({ length: 16 }, (_, n) => `plant-${n}`).join(','),
  // a slug past the length limit
  `${'a'.repeat(161)}`,
  `${'a'.repeat(160)}`,
  `${'a'.repeat(161)},peace-lily`,
]

test('both readers agree on every link', () => {
  for (const link of LINKS) {
    assert.deepEqual(
      parseInTheShop(link),
      parseForTheCard(link),
      `the page and the preview card disagree about ${JSON.stringify(link)}`,
    )
  }
})

test('both readers agree about nothing at all', () => {
  for (const nothing of [undefined, null]) {
    assert.deepEqual(parseInTheShop(nothing), parseForTheCard(nothing), String(nothing))
  }
})

test('the caps are the same number on both sides', () => {
  assert.equal(MAX_ITEMS, share.MAX_ORDER_PLANTS)
  assert.equal(MAX_QTY, share.MAX_ORDER_QTY)
})

test('a link built by the shop is read back as the same order', () => {
  const items = [
    { slug: 'philodendron-birkin', qty: 2, availability: 'in_stock' },
    { slug: 'neon-pothos', qty: 1, availability: 'in_stock' },
    { slug: 'zz-plant', qty: 9, availability: 'ask' },
    { slug: 'gone-plant', qty: 3, availability: 'sold_out' },
  ]

  const url = new URL(orderUrl(items, 'https://shop.example'))

  const expected = [
    { slug: 'philodendron-birkin', qty: 2 },
    { slug: 'neon-pothos', qty: 1 },
    { slug: 'zz-plant', qty: 9 },
  ]
  assert.deepEqual(parseInTheShop(url.searchParams.get('p')), expected)
  assert.deepEqual(parseForTheCard(url.searchParams.get('p')), expected)
})
