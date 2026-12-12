import test from 'node:test'
import assert from 'node:assert/strict'
import { MAX_QTY, buyNow, buyNowPath, canBuy, payWords, readBuyNow, stepQuantity } from './model.js'

const lily = { slug: 'peace-lily', price_minor: 39900, availability: 'in_stock' }

test('Buy is for a plant that has a price and is in stock', () => {
  assert.equal(canBuy(lily), true)
  assert.equal(canBuy({ ...lily, price_minor: null }), false)
  assert.equal(canBuy({ ...lily, availability: 'sold_out' }), false)
  // "Ask us" keeps its own question: whether there is one to sell.
  assert.equal(canBuy({ ...lily, availability: 'ask' }), false)
  assert.equal(canBuy(null), false)
})

test('the checkout address names the plant, and the size and how many only when needed', () => {
  assert.equal(buyNowPath(buyNow('peace-lily')), '/checkout?buy=peace-lily')
  assert.equal(buyNowPath(buyNow('peace-lily', 12, 3)), '/checkout?buy=peace-lily&size=12&qty=3')
})

test('reading it back gives what was written', () => {
  for (const item of [buyNow('peace-lily'), buyNow('zz-plant-2', 7, 9)]) {
    const search = new URLSearchParams(buyNowPath(item).split('?')[1])
    assert.deepEqual(readBuyNow(search), item)
  }
})

test('an address with no plant is the cart’s checkout', () => {
  assert.equal(readBuyNow(new URLSearchParams('')), null)
  assert.equal(readBuyNow(new URLSearchParams('buy=')), null)
  assert.equal(readBuyNow(new URLSearchParams('buy=../admin')), null)
  assert.equal(readBuyNow(new URLSearchParams('buy=Peace Lily')), null)
})

test('anything odd typed into it is let go, not sent', () => {
  const read = (query) => readBuyNow(new URLSearchParams(query))
  assert.equal(read('buy=peace-lily&qty=0').quantity, 1)
  assert.equal(read('buy=peace-lily&qty=10').quantity, 1)
  assert.equal(read('buy=peace-lily&qty=2.5').quantity, 1)
  assert.equal(read('buy=peace-lily&qty=x').quantity, 1)
  assert.equal(read('buy=peace-lily&size=-3').variant_id, null)
  assert.equal(read('buy=peace-lily&size=1e3').variant_id, null)
})

test('how many stays between 1 and the most an order takes', () => {
  assert.equal(stepQuantity(1, -1), 1)
  assert.equal(stepQuantity(1, 1), 2)
  assert.equal(stepQuantity(MAX_QTY, 1), MAX_QTY)
  assert.equal(MAX_QTY, 9)
})

test('the sheet says how the customer will pay', () => {
  assert.match(payWords('payu'), /PayU, by UPI, card or netbanking/)
  assert.match(payWords('none'), /Nothing is charged now/)
})
