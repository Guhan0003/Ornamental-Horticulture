import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  MAX_SIZES,
  addSize,
  blankSize,
  makeDefault,
  moveSize,
  ownDetails,
  plantPricesFromApi,
  priceSummary,
  removeSize,
  serverSizeErrors,
  sizesFromApi,
  sizesSignature,
  toSizesPayload,
  toStock,
  updateSize,
  validateSizes,
} from './sizes.js'

const variant = (fields) => ({
  id: 1,
  label: '',
  sku: null,
  price_minor: 39900,
  original_price_minor: null,
  currency: 'INR',
  price_note: '',
  availability: 'in_stock',
  stock_quantity: null,
  sort_order: 0,
  is_default: true,
  ...fields,
})

const plant = { price: '399', original_price: '499', price_note: 'with pot', availability: 'in_stock' }

const two = () =>
  sizesFromApi([
    variant({ id: 1, label: '6-inch pot', price_minor: 39900 }),
    variant({
      id: 2, label: '8-inch pot', sku: 'PL-8', price_minor: 59900, original_price_minor: 69900,
      price_note: '8-inch', availability: 'ask', stock_quantity: 3, is_default: false, sort_order: 1,
    }),
  ])

test('sizes from the API become rupees and text, keyed by id', () => {
  const [first, second] = two()
  assert.equal(first.key, 'id-1')
  assert.deepEqual(
    { ...second, key: undefined },
    {
      key: undefined, id: 2, label: '8-inch pot', sku: 'PL-8', stock: '3', price: '599',
      original_price: '699', price_note: '8-inch', availability: 'ask', is_default: false,
    },
  )
  assert.equal(first.sku, '')
  assert.equal(first.stock, '')
})

test('the default size gives the plant its price fields', () => {
  assert.deepEqual(
    plantPricesFromApi([variant({ price_minor: 7550, availability: 'sold_out', is_default: true })]),
    { price: '75.50', original_price: '', price_note: '', availability: 'sold_out' },
  )
  assert.deepEqual(plantPricesFromApi([]), {})
})

test('a single default size, untouched, round-trips to the same payload it came from', () => {
  // The "no sizes mentioned" case: what would be sent is exactly what is stored.
  const stored = variant({ id: 7, price_minor: 39900, original_price_minor: 49900, price_note: 'with pot' })
  const sizes = sizesFromApi([stored])
  assert.deepEqual(toSizesPayload(sizes, plant), {
    variants: [{
      id: 7, label: '', sku: null, price_minor: 39900, original_price_minor: 49900,
      price_note: 'with pot', availability: 'in_stock', stock_quantity: null, is_default: true,
    }],
  })
})

test("changing the plant's price does not count as changing the sizes", () => {
  const sizes = two()
  const before = sizesSignature(sizes)
  // The default's price fields are the plant's; editing them leaves the list alone.
  assert.equal(sizesSignature(updateSize(sizes, 'id-1', { price: '450' })), before)
  assert.notEqual(sizesSignature(updateSize(sizes, 'id-1', { sku: 'X' })), before)
  assert.notEqual(sizesSignature(updateSize(sizes, 'id-2', { price: '650' })), before)
  assert.notEqual(sizesSignature(moveSize(sizes, 'id-2', -1)), before)
  assert.equal(sizesSignature(null), '')
})

test('the payload takes the default size prices from the plant', () => {
  const body = toSizesPayload(two(), { ...plant, price: '410', price_note: '  6-inch  ' })
  assert.deepEqual(body.variants[0], {
    id: 1, label: '6-inch pot', sku: null, price_minor: 41000, original_price_minor: 49900,
    price_note: '6-inch', availability: 'in_stock', stock_quantity: null, is_default: true,
  })
  assert.deepEqual(body.variants[1], {
    id: 2, label: '8-inch pot', sku: 'PL-8', price_minor: 59900, original_price_minor: 69900,
    price_note: '8-inch', availability: 'ask', stock_quantity: 3, is_default: false,
  })
})

test('a new size is sent without an id, an empty price is price on request', () => {
  const sizes = addSize(two())
  const added = sizes[2]
  const body = toSizesPayload(updateSize(sizes, added.key, { label: ' Large ', sku: ' ', stock: '0' }), plant)
  assert.deepEqual(body.variants[2], {
    label: 'Large', sku: null, price_minor: null, original_price_minor: null, price_note: '',
    availability: 'in_stock', stock_quantity: 0, is_default: false,
  })
})

test('adding stops at the limit, the default cannot be removed, moving stays in bounds', () => {
  let sizes = two()
  for (let i = 0; i < 20; i++) sizes = addSize(sizes)
  assert.equal(sizes.length, MAX_SIZES)

  assert.equal(removeSize(two(), 'id-1').length, 2)
  assert.deepEqual(removeSize(two(), 'id-2').map((s) => s.id), [1])

  assert.deepEqual(moveSize(two(), 'id-1', -1).map((s) => s.id), [1, 2])
  assert.deepEqual(moveSize(two(), 'id-1', 1).map((s) => s.id), [2, 1])
  assert.deepEqual(moveSize(two(), 'id-2', 1).map((s) => s.id), [1, 2])
})

test('making another size the default swaps prices with the plant, losing nothing', () => {
  const { sizes, plantPatch } = makeDefault(two(), 'id-2', plant)
  assert.deepEqual(plantPatch, { price: '599', original_price: '699', price_note: '8-inch', availability: 'ask' })
  const [old, chosen] = sizes
  assert.equal(old.is_default, false)
  assert.deepEqual(
    [old.price, old.original_price, old.price_note, old.availability],
    ['399', '499', 'with pot', 'in_stock'],
  )
  assert.equal(chosen.is_default, true)
  // The chosen size's SKU, name and stock stay its own.
  assert.deepEqual([chosen.label, chosen.sku, chosen.stock], ['8-inch pot', 'PL-8', '3'])

  // And the payload after the swap is what the backend should store.
  const body = toSizesPayload(sizes, { ...plant, ...plantPatch })
  assert.deepEqual(body.variants.map((v) => [v.id, v.price_minor, v.is_default]), [
    [1, 39900, false],
    [2, 59900, true],
  ])
})

test('making the default the default changes nothing', () => {
  const sizes = two()
  assert.deepEqual(makeDefault(sizes, 'id-1', plant), { sizes, plantPatch: {} })
})

test('one size needs no name; several do', () => {
  const [only] = sizesFromApi([variant({ label: '' })])
  assert.deepEqual(validateSizes([only]), {})

  const sizes = [only, blankSize()]
  const errors = validateSizes(sizes)
  assert.match(errors[`${only.key}.label`], /Give each size a name/)
  assert.match(errors[`${sizes[1].key}.label`], /Give each size a name/)
})

test('names are compared ignoring case, SKUs exactly', () => {
  const sizes = updateSize(updateSize(two(), 'id-2', { label: '6-INCH POT ', sku: 'A' }), 'id-1', { sku: 'A' })
  const errors = validateSizes(sizes)
  assert.equal(errors['id-1.label'], 'Two sizes have this name.')
  assert.equal(errors['id-2.label'], 'Two sizes have this name.')
  assert.equal(errors['id-1.sku'], 'Two sizes have this SKU.')
  assert.equal(errors['id-2.sku'], 'Two sizes have this SKU.')

  assert.deepEqual(validateSizes(updateSize(sizes, 'id-2', { label: 'Large', sku: 'a' })), {})
})

test("a size's own prices and stock are checked as the backend would", () => {
  const check = (patch) => validateSizes(updateSize(two(), 'id-2', patch))
  assert.deepEqual(check({}), {})
  assert.deepEqual(check({ price: '', original_price: '' }), {})
  assert.match(check({ price: 'abc' })['id-2.price'], /numbers only/)
  assert.match(check({ price: '0' })['id-2.price'], /between ₹1/)
  assert.match(check({ price: '0.001' })['id-2.price'], /numbers only/)
  assert.match(check({ price: '20000000' })['id-2.price'], /between/)
  assert.match(check({ price: '', original_price: '500' })['id-2.original_price'], /price first/)
  assert.match(check({ price: '700', original_price: '699' })['id-2.original_price'], /higher/)
  assert.match(check({ stock: '-1' })['id-2.stock'], /whole number/)
  assert.match(check({ stock: '2.5' })['id-2.stock'], /whole number/)
  assert.match(check({ stock: '100001' })['id-2.stock'], /whole number/)
  assert.deepEqual(check({ stock: '100000' }), {})
  assert.match(check({ price_note: 'x'.repeat(121) })['id-2.price_note'], /120/)
  assert.match(check({ label: 'x'.repeat(81) })['id-2.label'], /80/)
  assert.match(check({ sku: 'x'.repeat(65) })['id-2.sku'], /64/)
})

test("the default's prices are left to the plant's own checks", () => {
  // The default carries no prices of its own in the form, whatever is in them.
  assert.deepEqual(validateSizes(updateSize(two(), 'id-1', { price: 'abc' })), {})
})

test('exactly one default', () => {
  const none = two().map((size) => ({ ...size, is_default: false }))
  assert.match(validateSizes(none).sizes, /exactly one/)
})

test('stock is empty for not counted, a whole number otherwise', () => {
  assert.equal(toStock(''), null)
  assert.equal(toStock(' 12 '), 12)
  assert.equal(toStock('1,000'), 1000)
  assert.ok(Number.isNaN(toStock('a')))
})

test("the server's sentences land next to the field they are about", () => {
  const sizes = updateSize(two(), 'id-1', { sku: 'ZZ-1' })
  assert.deepEqual(serverSizeErrors('The SKU ZZ-1 is already used by another plant.', sizes), {
    'id-1.sku': 'The SKU ZZ-1 is already used by another plant.',
  })

  const clash = updateSize(two(), 'id-1', { sku: 'PL-8' })
  assert.deepEqual(Object.keys(serverSizeErrors('Two sizes have the same SKU.', clash)), ['id-1.sku', 'id-2.sku'])

  const named = updateSize(two(), 'id-2', { label: '6-inch POT' })
  assert.deepEqual(Object.keys(serverSizeErrors('Two sizes have the same name. Give each size its own.', named)), [
    'id-1.label', 'id-2.label',
  ])

  const unnamed = updateSize(two(), 'id-2', { label: '' })
  assert.deepEqual(Object.keys(serverSizeErrors('Give each size a name, such as "6-inch pot", when there is more than one.', unnamed)), ['id-2.label'])

  assert.deepEqual(serverSizeErrors('One of these sizes no longer exists. Reload the page and try again.', two()), {
    sizes: 'One of these sizes no longer exists. Reload the page and try again.',
  })
})

test("FastAPI's field problems, as lib/api.js flattens them, land on the right size", () => {
  const message = [
    'variants › 1 › price_minor: Input should be greater than or equal to 1',
    'variants › 1: Value error, The original price must be higher than the price.',
    'variants › 0 › stock_quantity: Input should be greater than or equal to 0',
  ].join('\n')
  assert.deepEqual(serverSizeErrors(message, two()), {
    'id-2.price': 'Input should be greater than or equal to 1',
    'id-2.original_price': 'The original price must be higher than the price.',
    'id-1.stock': 'Input should be greater than or equal to 0',
  })
  assert.deepEqual(serverSizeErrors('variants: List should have at most 10 items', two()), {
    sizes: 'variants: List should have at most 10 items',
  })
})

test('summaries say what a size is without its inputs', () => {
  const [, second] = two()
  assert.equal(priceSummary(second).replace(/ /g, ' '), '₹599 (was ₹699) · Ask us · 8-inch')
  assert.equal(priceSummary({ ...second, price: '', original_price: '' }), 'Price on request · Ask us · 8-inch')
  assert.equal(ownDetails(second), '8-inch pot · SKU PL-8 · 3 in stock')
  assert.equal(ownDetails({ ...second, stock: '0' }), '8-inch pot · SKU PL-8 · none left')
  assert.equal(ownDetails({ ...second, label: '', sku: '', stock: '' }), '')
})
