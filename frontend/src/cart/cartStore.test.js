// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { FULL, createCartStore } from './cartStore.js'
import { MAX_ITEMS, snapshot } from './lines.js'
import { CART_KEY, LEGACY_LIST_KEY, cartBox } from './storage.js'
import { deferred, fakeLocks, fakeRemote, fakeSession, fakeStorage, plant, settle } from './testkit.js'

const lily = plant('peace-lily', { price_minor: 39900 })
const zz = plant('zz-plant')
const large = { id: 7, label: 'Large', is_default: false, price_minor: 59900, availability: 'in_stock' }

function setup({ storage = fakeStorage(), session = fakeSession(), remote = fakeRemote(), locks = null } = {}) {
  const store = createCartStore({ box: cartBox(storage), session, loadRemote: async () => remote, locks })
  const slugs = () => store.getState().items.map((line) => `${line.slug}×${line.qty}`)
  const stored = () => cartBox(storage).read().map((line) => `${line.slug}×${line.qty}`)
  return { store, storage, session, remote, slugs, stored }
}

/* ---------------- a guest ---------------- */

test('a guest’s cart lives on the phone: add, change, remove', () => {
  const { store, slugs, stored } = setup()

  store.add(lily)
  store.add(zz)
  store.setQty(store.getState().items[0], 3)
  assert.deepEqual(slugs(), ['peace-lily×3', 'zz-plant×1'])
  assert.deepEqual(stored(), ['peace-lily×3', 'zz-plant×1'])

  store.remove(store.getState().items[1])
  assert.deepEqual(stored(), ['peace-lily×3'])
  store.clear()
  assert.deepEqual(stored(), [])
})

test('adding says so, for the live region', () => {
  const { store } = setup()
  store.add(lily)
  assert.deepEqual(
    [store.getState().message.text, store.getState().message.tone],
    ['Peace Lily added to your cart.', 'done'],
  )
})

test('the limits are kept, with a plain message', () => {
  const { store } = setup()
  for (let n = 0; n < MAX_ITEMS; n += 1) store.add(plant(`plant-${n}`))
  store.add(lily)
  assert.equal(store.getState().items.length, MAX_ITEMS)
  assert.deepEqual([store.getState().message.text, store.getState().message.tone], [FULL, 'error'])

  store.setQty(store.getState().items[0], 40)
  assert.equal(store.getState().items[0].qty, 9)

  store.add(plant('rare', { availability: 'sold_out' }))
  assert.equal(store.getState().message.text, 'Rare is sold out.')
})

test('a guest’s My list from before the cart is still there', () => {
  const storage = fakeStorage({ [LEGACY_LIST_KEY]: JSON.stringify([{ ...snapshot(lily), qty: 2 }]) })
  const { slugs } = setup({ storage })
  assert.deepEqual(slugs(), ['peace-lily×2'])
  assert.equal(storage.map.has(LEGACY_LIST_KEY), false)
  assert.ok(storage.map.has(CART_KEY))
})

test('opening a guest’s cart brings its prices up to date from the shop', async () => {
  const { store } = setup()
  store.add(lily)
  await store.refresh([{ ...lily, price_minor: 41000 }])
  assert.equal(store.getState().items[0].price_minor, 41000)
})

/* ---------------- signing in ---------------- */

test('signing in merges the phone’s cart once, then forgets it on the phone', async () => {
  const { store, session, remote, slugs, stored } = setup()
  store.add(lily)
  store.setQty(store.getState().items[0], 2)

  session.signIn()
  assert.equal(store.getState().status, 'loading')
  assert.deepEqual(slugs(), ['peace-lily×2'], 'the phone’s lines stay on screen while it merges')
  await settle()

  assert.deepEqual(remote.calls, [['mergeCart', [{ slug: 'peace-lily', variant_id: null, quantity: 2 }]]])
  assert.deepEqual(slugs(), ['peace-lily×2'])
  assert.deepEqual(stored(), [])
  assert.equal(store.getState().status, 'ready')
  assert.match(store.getState().message.text, /1 plant from this phone is in your cart now/)

  // Renewing the token announces the same customer again: nothing is merged twice.
  session.renew()
  await settle()
  assert.equal(remote.calls.length, 1)
})

test('with nothing on the phone, signing in only reads the server’s cart', async () => {
  const remote = fakeRemote()
  remote.cart = [{ slug: 'zz-plant', variant_id: null, id: 3, quantity: 4 }]
  const { session, slugs } = setup({ remote })

  session.signIn()
  await settle()

  assert.deepEqual(remote.calls, [['getCart']])
  assert.deepEqual(slugs(), ['zz-plant×4'])
})

test('the phone keeps its lines until the server confirms the merge', async () => {
  const answer = deferred()
  const remote = fakeRemote({ mergeCart: () => answer.promise })
  const { store, session, stored } = setup({ remote })
  store.add(lily)

  session.signIn()
  await settle()
  assert.deepEqual(stored(), ['peace-lily×1'])

  answer.reject(Object.assign(new Error('Could not reach the server. Check your connection and try again.'), { status: 0 }))
  await settle()
  assert.deepEqual(stored(), ['peace-lily×1'], 'a failed merge loses nothing')
  assert.equal(store.getState().status, 'failed')
  assert.equal(store.getState().message.tone, 'error')
})

test('after a failed merge, the next change merges first', async () => {
  let fail = true
  const remote = fakeRemote()
  const merge = remote.mergeCart
  remote.mergeCart = async (items) => {
    if (fail) throw new Error('down')
    return merge(items)
  }
  const { store, session, slugs, stored } = setup({ remote })
  store.add(lily)
  session.signIn()
  await settle()

  fail = false
  store.add(zz)
  await settle()
  await settle()

  assert.deepEqual(stored(), [])
  assert.deepEqual(slugs(), ['peace-lily×1', 'zz-plant×1'])
})

test('two tabs signing in at once merge the phone’s cart once between them', async () => {
  const storage = fakeStorage()
  const locks = fakeLocks()
  const remote = fakeRemote()
  const first = setup({ storage, locks, remote })
  first.store.add(lily)
  first.store.setQty(first.store.getState().items[0], 2)
  const second = setup({ storage, locks, remote, session: fakeSession() })

  first.session.signIn()
  second.session.signIn()
  await settle()
  await settle()

  assert.deepEqual(remote.calls.map(([name]) => name), ['mergeCart', 'getCart'])
  assert.deepEqual(second.slugs(), ['peace-lily×2'])
  assert.deepEqual(remote.cart.map((line) => line.quantity), [2], 'not doubled')
})

/* ---------------- signed in ---------------- */

async function signedIn(remote = fakeRemote()) {
  const kit = setup({ remote })
  kit.session.signIn()
  await settle()
  remote.calls.length = 0
  return kit
}

test('a change shows at once and is replaced by the server’s answer', async () => {
  const answer = deferred()
  const remote = fakeRemote()
  const kit = await signedIn(remote)
  kit.store.add(lily)
  await settle()

  remote.setCartQuantity = async (id, quantity) => {
    remote.calls.push(['setCartQuantity', id, quantity])
    await answer.promise
    remote.cart[0].quantity = quantity
    return { ...(await remote.getCart()), notices: [] }
  }
  kit.store.setQty(kit.store.getState().items[0], 5)
  assert.deepEqual(kit.slugs(), ['peace-lily×5'], 'optimistic')
  answer.resolve()
  await settle()
  assert.deepEqual(kit.slugs(), ['peace-lily×5'])
  assert.deepEqual(kit.stored(), [], 'a signed-in cart is never written to the phone')
})

test('a refused change is taken back, and the customer is told why', async () => {
  const remote = fakeRemote()
  remote.cart = [{ slug: 'peace-lily', variant_id: null, id: 4, quantity: 1 }]
  const kit = await signedIn(remote)
  remote.setCartQuantity = async () => {
    throw new Error('Choose between 1 and 9 of each plant.')
  }

  kit.store.setQty(kit.store.getState().items[0], 3)
  assert.deepEqual(kit.slugs(), ['peace-lily×3'])
  await settle()

  assert.deepEqual(kit.slugs(), ['peace-lily×1'])
  assert.deepEqual(kit.store.getState().message, {
    id: kit.store.getState().message.id,
    text: 'Could not change peace-lily. Choose between 1 and 9 of each plant.',
    tone: 'error',
  })
})

test('only the failed change is taken back, not the ones after it', async () => {
  const remote = fakeRemote()
  const kit = await signedIn(remote)
  const original = remote.mergeCart
  remote.mergeCart = async (items) => {
    if (items[0].slug === 'peace-lily') throw new Error('down')
    return original(items)
  }

  kit.store.add(lily)
  kit.store.add(zz)
  assert.deepEqual(kit.slugs(), ['peace-lily×1', 'zz-plant×1'])
  await settle()
  await settle()

  assert.deepEqual(kit.slugs(), ['zz-plant×1'])
})

test('adding when signed in sends one entry to the merge, with the chosen size', async () => {
  const kit = await signedIn()
  kit.store.add(lily, large)
  await settle()
  assert.deepEqual(kit.remote.calls, [['mergeCart', [{ slug: 'peace-lily', variant_id: 7, quantity: 1 }]]])
  assert.deepEqual(kit.store.getState().items.map((line) => [line.variant_id, line.size]), [[7, 'Large']])
})

test('a plant the server could not add comes back out, with the reason', async () => {
  const kit = await signedIn(
    fakeRemote({ mergeCart: () => ({ lines: [], notices: [], skipped: [{ slug: 'peace-lily', reason: 'not_found' }] }) }),
  )
  kit.store.add(lily)
  await settle()
  assert.deepEqual(kit.slugs(), [])
  assert.equal(kit.store.getState().message.text, 'Could not add Peace Lily. Peace Lily is no longer in the shop.')
})

test('the server’s line problems are on the line', async () => {
  const remote = fakeRemote()
  const limited = { code: 'limited_stock', message: 'Only 1 left. Lower the quantity to 1 to order it.', available: 1 }
  remote.cart = [{ slug: 'peace-lily', variant_id: null, id: 4, quantity: 2, extra: { problems: [limited] } }]
  const kit = await signedIn(remote)
  assert.deepEqual(kit.store.getState().items[0].problems, [limited])
})

test('the server’s notice about a capped quantity is passed on', async () => {
  const remote = fakeRemote()
  remote.cart = [{ slug: 'peace-lily', variant_id: null, id: 4, quantity: 1 }]
  const kit = await signedIn(remote)
  const notice = { code: 'quantity_capped', variant_id: 4, quantity: 2, message: 'Only 2 left, so your cart has 2.' }
  remote.setCartQuantity = async () => ({ ...(await fakeRemote().getCart()), lines: [], notices: [notice] })

  kit.store.setQty(kit.store.getState().items[0], 5)
  await settle()
  assert.equal(kit.store.getState().message.text, 'Only 2 left, so your cart has 2.')
})

/* ---------------- signing out ---------------- */

test('signing out goes back to the phone’s cart, empty, and drops answers still on their way', async () => {
  const answer = deferred()
  const remote = fakeRemote()
  remote.cart = [{ slug: 'zz-plant', variant_id: null, id: 3, quantity: 4 }]
  const kit = await signedIn(remote)
  remote.setCartQuantity = () => answer.promise

  kit.store.setQty(kit.store.getState().items[0], 6)
  kit.session.signOut()
  assert.equal(kit.store.getState().mode, 'guest')
  assert.deepEqual(kit.slugs(), [])

  answer.resolve(await fakeRemote().getCart())
  await settle()
  assert.deepEqual(kit.slugs(), [])
  assert.deepEqual(kit.stored(), [], 'the server’s cart is not copied to the phone')

  // A guest again: the phone's cart works as before.
  kit.store.add(lily)
  assert.deepEqual(kit.stored(), ['peace-lily×1'])
})
