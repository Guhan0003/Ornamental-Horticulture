/**
 * The lines of a cart, and the rules for changing them.
 *
 * A cart has two homes (see synced.js): a guest's lives on the phone, and a
 * signed-in customer's lives on the server. Whichever home it comes from, the
 * shop draws it as the same list of lines, so every button, the sheet and the
 * WhatsApp message read one shape:
 *
 *   {
 *     key,            'peace-lily:default' or 'peace-lily:12', unique in a cart
 *     slug,           the plant's address
 *     variant_id,     null for the plant's default size, else the size's id
 *     size,           the size's name ('6-inch pot'), '' when it has none
 *     name, price_minor, currency, price_note, availability,
 *     image: { url, background },
 *     qty,            1–9
 *     max_qty,        the most the steppers allow: 9, or fewer when the shop counts its stock
 *     problems,       [{ code, message, available? }]: what keeps it from being ordered
 *     pending,        true while the server has not yet confirmed it
 *   }
 *
 * A phone keeps only what it needs to draw a line before the catalogue loads:
 * the plant, the size, how many, and a small copy of the name, photo and price,
 * which are refreshed from the catalogue whenever the cart is opened. A
 * signed-in cart keeps nothing on the phone; the server answers with today's
 * prices every time.
 *
 * Nothing here touches the page, the browser or the network, so all of it is
 * tested under `node --test`.
 */

/** A message with more than this many plants gets too long to read in a chat. Keep in step with app/services/cart.py. */
export const MAX_ITEMS = 15
/** The most of one plant a cart holds. Keep in step with app/services/cart.py. */
export const MAX_QTY = 9

const AVAILABILITY = ['in_stock', 'ask', 'sold_out']

/** Into 1–9, whatever was given. */
export const clampQty = (value) => {
  const n = Math.trunc(Number(value))
  return Number.isFinite(n) ? Math.min(MAX_QTY, Math.max(1, n)) : 1
}

/* ---------------- what a line is ---------------- */

/**
 * The size a line is for, as a cart stores it: null for the plant's default
 * size (all a plant had before sizes, and all most plants have), else the
 * size's id. A size the shop marks as the default is stored as null too, so
 * the same plant added from its card and from its size picker is one line.
 */
export const variantOf = (size) => (size && !size.is_default && Number.isInteger(size.id) ? size.id : null)

export const lineKey = (slug, variantId = null) => `${slug}:${variantId ?? 'default'}`

export const isLine = (line, slug, variantId = null) =>
  line.slug === slug && (line.variant_id ?? null) === (variantId ?? null)

export const hasLine = (lines, slug, variantId = null) => lines.some((line) => isLine(line, slug, variantId))

export const isSoldOut = (line) => line.availability === 'sold_out'

/**
 * What a phone remembers about a plant (and the size chosen, if any): enough to
 * draw its line and write its part of the message, and nothing that would go
 * stale for long.
 */
export function snapshot(plant, size = null) {
  const chosen = size && !size.is_default ? size : null
  return {
    slug: plant.slug,
    variant_id: variantOf(size),
    size: (size?.label ?? '').slice(0, 80),
    name: plant.common_name,
    price_minor: (chosen ?? plant).price_minor ?? null,
    currency: plant.currency || 'INR',
    price_note: (chosen ?? plant).price_note || '',
    availability: (chosen ?? plant).availability || 'in_stock',
    image: { url: plant.image?.url || '', background: plant.image?.background || '' },
  }
}

/* ---------------- changing a phone's cart (each returns a new list) ---------------- */

/**
 * Why this plant cannot be added, or null if it can: 'present' (already in the
 * cart), 'sold_out' or 'full'.
 */
export function addRefusal(lines, plant, size = null) {
  if (hasLine(lines, plant.slug, variantOf(size))) return 'present'
  if ((size ?? plant).availability === 'sold_out') return 'sold_out'
  if (lines.length >= MAX_ITEMS) return 'full'
  return null
}

/** Add one of a plant. Nothing happens if it cannot be added (see addRefusal). */
export function addLine(lines, plant, size = null) {
  if (addRefusal(lines, plant, size)) return lines
  return [...lines, { ...snapshot(plant, size), qty: 1 }]
}

export function removeLine(lines, slug, variantId = null) {
  const next = lines.filter((line) => !isLine(line, slug, variantId))
  return next.length === lines.length ? lines : next
}

export function setLineQty(lines, slug, variantId, qty) {
  const wanted = clampQty(qty)
  let changed = false
  const next = lines.map((line) => {
    if (!isLine(line, slug, variantId) || line.qty === wanted) return line
    changed = true
    return { ...line, qty: wanted }
  })
  return changed ? next : lines
}

/**
 * Bring a phone's cart up to date with the shop's plant list: today's price and
 * stock, and a plant that has since been taken off the site drops out.
 *
 * A line for a size other than the default keeps its own price and stock: the
 * catalogue only carries the default's. (Sizes are read again when the plant's
 * page is opened.)
 *
 * An empty list from the shop is taken as "could not load", not as "every plant
 * is gone", so a bad connection can never empty someone's cart.
 */
export function refreshLines(lines, plants) {
  if (!Array.isArray(plants) || plants.length === 0) return lines

  const current = new Map(plants.map((plant) => [plant.slug, plant]))
  return lines
    .filter((line) => current.has(line.slug))
    .map((line) => {
      const plant = current.get(line.slug)
      if (line.variant_id == null) return { ...snapshot(plant), size: line.size, qty: line.qty }
      return { ...line, name: plant.common_name, image: snapshot(plant).image }
    })
}

/* ---------------- what is wrong with a line ---------------- */

const SOLD_OUT = 'Sold out. Remove it, or save it for later to hear when it is back.'

/**
 * A phone's line, worked out on the phone: the same codes the server uses
 * (app/services/cart.py), in words for someone who orders on WhatsApp. Only the
 * server knows the stock count, so `limited_stock` only ever comes from it.
 */
export function guestProblems(line) {
  if (isSoldOut(line)) return [{ code: 'sold_out', message: SOLD_OUT }]
  if (line.price_minor == null) {
    return [{ code: 'price_on_request', message: 'Price on request. We will tell you the price on WhatsApp.' }]
  }
  return []
}

/** A phone's line, ready to draw. */
export const guestView = (line) => ({
  ...line,
  key: lineKey(line.slug, line.variant_id),
  max_qty: MAX_QTY,
  problems: guestProblems(line),
})

/**
 * The server's cart (GET /account/cart), as lines to draw. The default size is
 * keyed as on the phone, so a line keeps its place when a guest's cart becomes
 * the account's.
 */
export function serverView(cart) {
  return (cart?.lines ?? []).map((line) => {
    const variantId = line.variant?.is_default ? null : line.variant_id
    return {
      key: lineKey(line.plant.slug, variantId),
      slug: line.plant.slug,
      variant_id: variantId,
      server_id: line.variant_id,
      size: line.variant?.label ?? '',
      name: line.plant.common_name,
      price_minor: line.unit_price_minor,
      currency: line.currency || 'INR',
      price_note: line.variant?.price_note ?? '',
      availability: line.availability,
      image: { url: line.plant.image?.url ?? '', background: line.plant.image?.background ?? '' },
      qty: line.quantity,
      max_qty: line.stock_quantity > 0 ? Math.min(MAX_QTY, line.stock_quantity) : MAX_QTY,
      problems: line.problems ?? [],
    }
  })
}

/** The server's line for this plant and size, to find the id a change is sent to. */
export const serverLine = (cart, slug, variantId = null) =>
  serverView(cart).find((line) => isLine(line, slug, variantId)) ?? null

/** A phone's line as the merge at sign-in takes it (POST /account/cart/merge). */
export const toMergeItem = (line) => ({ slug: line.slug, variant_id: line.variant_id ?? null, quantity: line.qty })

/* ---------------- what the phone remembers ---------------- */

const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/

/**
 * Saved lines, read back. The phone's storage is the customer's to edit, and
 * older versions of the shop leave their own shapes behind, so anything that is
 * not a plausible line is dropped rather than trusted. Reads both the current
 * shape and My list's (which had no sizes).
 */
export function parseLines(data) {
  if (!Array.isArray(data)) return []

  const seen = new Set()
  const lines = []
  for (const raw of data) {
    if (!raw || typeof raw.slug !== 'string' || typeof raw.name !== 'string') continue
    if (!SLUG.test(raw.slug) || raw.slug.length > 160) continue
    const variantId = Number.isInteger(raw.variant_id) && raw.variant_id > 0 ? raw.variant_id : null
    const key = lineKey(raw.slug, variantId)
    if (seen.has(key)) continue
    seen.add(key)

    lines.push({
      slug: raw.slug,
      variant_id: variantId,
      size: typeof raw.size === 'string' ? raw.size.slice(0, 80) : '',
      name: raw.name.slice(0, 200),
      price_minor: Number.isInteger(raw.price_minor) && raw.price_minor >= 0 ? raw.price_minor : null,
      currency: typeof raw.currency === 'string' && /^[A-Z]{3}$/.test(raw.currency) ? raw.currency : 'INR',
      price_note: typeof raw.price_note === 'string' ? raw.price_note.slice(0, 120) : '',
      availability: AVAILABILITY.includes(raw.availability) ? raw.availability : 'in_stock',
      image: {
        url: typeof raw.image?.url === 'string' ? raw.image.url : '',
        background: typeof raw.image?.background === 'string' ? raw.image.background.slice(0, 7) : '',
      },
      qty: clampQty(raw.qty),
    })
    if (lines.length === MAX_ITEMS) break
  }
  return lines
}

/** What is written back: the stored fields only, never the drawn ones (key, problems). */
export const storedLine = ({ slug, variant_id, size, name, price_minor, currency, price_note, availability, image, qty }) => ({
  slug,
  variant_id: variant_id ?? null,
  size: size ?? '',
  name,
  price_minor,
  currency,
  price_note,
  availability,
  image,
  qty,
})

/* ---------------- ordering here ---------------- */

/**
 * What the cart's "Order here" button can do with these lines:
 *   'ready'       go to checkout
 *   'on_request'  a plant has no price yet, so the shop has to be asked on WhatsApp
 *   'nothing'     everything is sold out
 * Sold-out lines alongside others don't stop it: checkout shows them, to take out.
 */
export function orderHereState(lines) {
  const live = lines.filter((line) => !isSoldOut(line))
  if (live.length === 0) return 'nothing'
  if (live.some((line) => line.price_minor == null)) return 'on_request'
  return 'ready'
}

/* ---------------- the numbers ---------------- */

/**
 * What the cart adds up to. A sold-out line stays in the cart, so the customer
 * can see it and take it out, but it is not counted and not sent. The server
 * counts the same way (app/services/cart.py).
 */
export function totals(lines) {
  const live = lines.filter((line) => !isSoldOut(line))

  let total = 0
  let priced = 0
  let unpriced = 0
  let pieces = 0
  for (const line of live) {
    pieces += line.qty
    if (line.price_minor == null) {
      unpriced += 1
    } else {
      total += line.price_minor * line.qty
      priced += 1
    }
  }

  return {
    plants: live.length,
    pieces,
    total,
    priced,
    unpriced,
    soldOut: lines.length - live.length,
    currency: live.find((line) => line.price_minor != null)?.currency ?? 'INR',
  }
}
