/**
 * Stand-ins for the cart's tests: plants, a server cart, storage, a session, the
 * server and Web Locks. Not a test file itself, so importing it runs no tests.
 */

export const plant = (slug, extra = {}) => ({
  slug,
  common_name: slug
    .split('-')
    .map((word) => word[0].toUpperCase() + word.slice(1))
    .join(' '),
  price_minor: 29900,
  currency: 'INR',
  price_note: 'with white decor pot',
  availability: 'in_stock',
  image: { url: `https://img.example/${slug}.webp`, background: '#9b9d96', placeholder: 'data:image/webp;base64,AAAA' },
  ...extra,
})

export const serverCart = (...lines) => ({
  lines: lines.map(([slug, variantId, quantity, extra = {}]) => ({
    variant_id: variantId,
    plant: { slug, common_name: slug, image: { url: `/${slug}.webp`, alt: '', background: '#eee' } },
    variant: { label: extra.label ?? '', is_default: extra.is_default ?? true, price_note: '' },
    unit_price_minor: extra.price ?? 29900,
    original_price_minor: null,
    currency: 'INR',
    quantity,
    line_total_minor: (extra.price ?? 29900) * quantity,
    availability: extra.availability ?? 'in_stock',
    stock_quantity: null,
    added_at: '2026-12-01T00:00:00Z',
    problems: extra.problems ?? [],
  })),
  subtotal_minor: 0,
  currency: 'INR',
  item_count: 0,
  checkout_ready: true,
  problems: [],
  notices: [],
})

/** A localStorage stand-in. `broken` makes every call throw, as a switched-off one does. */
export function fakeStorage(entries = {}, { broken = false, full = false } = {}) {
  const map = new Map(Object.entries(entries))
  const check = () => {
    if (broken) throw new Error('SecurityError')
  }
  return {
    map,
    getItem: (key) => (check(), map.has(key) ? map.get(key) : null),
    setItem: (key, value) => {
      check()
      if (full) throw new Error('QuotaExceededError')
      map.set(key, String(value))
    },
    removeItem: (key) => (check(), map.delete(key)),
  }
}


/** A session store like account/session.js, driven by the test. */
export function fakeSession(status = 'signed_out', user = null) {
  let state = { status, user }
  const listeners = new Set()
  return {
    getState: () => state,
    subscribe(listener) {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    set(status, user = null) {
      state = { status, user }
      listeners.forEach((listener) => listener())
    },
    signIn(publicId = 'p1') {
      this.set('signed_in', { public_id: publicId, name: 'Asha' })
    },
    // A token renewal announces the same customer again.
    renew() {
      this.set('signed_in', { ...state.user })
    },
    signOut() {
      this.set('signed_out')
    },
  }
}

/**
 * The server calls the stores use, recording each one. `handlers[name](...args)`
 * gives the answer (or throws); by default the server keeps a real cart and list.
 */
export function fakeRemote(handlers = {}) {
  const calls = []
  const remote = { calls, cart: [], saved: [] }

  const cartAnswer = (extra = {}) => ({
    ...serverCart(...remote.cart.map((line) => [line.slug, line.id, line.quantity, line.extra])),
    ...extra,
  })
  let nextId = 100
  const defaults = {
    getCart: () => cartAnswer(),
    mergeCart(items) {
      for (const item of items) {
        const line = remote.cart.find((l) => l.slug === item.slug && (l.variant_id ?? null) === (item.variant_id ?? null))
        if (line) line.quantity = Math.min(9, line.quantity + item.quantity)
        else
          remote.cart.push({
            slug: item.slug,
            variant_id: item.variant_id ?? null,
            id: item.variant_id ?? (nextId += 1),
            quantity: item.quantity,
            extra: item.variant_id ? { is_default: false, label: 'Large' } : {},
          })
      }
      return cartAnswer({ skipped: [] })
    },
    setCartQuantity(id, quantity) {
      remote.cart.find((line) => line.id === id).quantity = quantity
      return cartAnswer()
    },
    removeFromCart(id) {
      remote.cart = remote.cart.filter((line) => line.id !== id)
      return cartAnswer()
    },
    clearCart() {
      remote.cart = []
      return cartAnswer()
    },
    listSaved: () => remote.saved.map(savedItem),
    mergeSaved(slugs) {
      const fresh = slugs.filter((slug) => !remote.saved.includes(slug))
      remote.saved = [...fresh, ...remote.saved]
      return { items: remote.saved.map(savedItem), skipped: [] }
    },
    savePlant(slug) {
      if (!remote.saved.includes(slug)) remote.saved = [slug, ...remote.saved]
      return savedItem(slug)
    },
    unsavePlant(slug) {
      remote.saved = remote.saved.filter((other) => other !== slug)
      return null
    },
  }

  for (const name of Object.keys(defaults)) {
    remote[name] = async (...args) => {
      calls.push([name, ...args])
      return (handlers[name] ?? defaults[name])(...args)
    }
  }
  return remote
}

export const savedItem = (slug) => ({
  slug,
  common_name: slug,
  image: { url: '', alt: '', background: '' },
  price_minor: 100,
  original_price_minor: null,
  currency: 'INR',
  price_note: '',
  availability: 'in_stock',
  added_at: '2026-12-01T00:00:00Z',
})

/** navigator.locks, one holder at a time per name, as a browser's are across tabs. */
export function fakeLocks() {
  const tails = new Map()
  return {
    request(name, task) {
      const run = (tails.get(name) ?? Promise.resolve()).then(() => task())
      tails.set(name, run.catch(() => {}))
      return run
    },
  }
}

/** A promise the test resolves or rejects when it wants. */
export function deferred() {
  let resolve
  let reject
  const promise = new Promise((yes, no) => {
    resolve = yes
    reject = no
  })
  return { promise, resolve, reject }
}

/** Let every pending promise run. */
export const settle = () => new Promise((resolve) => setTimeout(resolve, 0))
