/**
 * "Buy": the plant page's one button, which offers Buy now (checkout here, for
 * this plant alone) and Order on WhatsApp. The rules, as plain functions, so they
 * are tested without a browser (model.test.js).
 *
 * The server decides what can really be ordered and at what price
 * (app/services/orders/checkout.py); this only decides what to offer.
 */
import { MAX_QTY } from '../cart/lines.js'

const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/

/**
 * Whether a plant (in the size shown) gets the Buy button: priced and in stock,
 * the plants whose button said "Order on WhatsApp". Anything else keeps its own
 * WhatsApp question: "Ask for the price", "Check availability", "Ask when it's back".
 */
export const canBuy = (plant) => plant?.price_minor != null && plant.availability === 'in_stock'

/** What checkout is asked for: one plant, its size (null: the default) and how many. */
export function buyNow(slug, variantId = null, quantity = 1) {
  return { slug, variant_id: variantId ?? null, quantity }
}

/** The checkout's address for it: /checkout?buy=peace-lily&size=12&qty=2. */
export function buyNowPath(item) {
  const query = new URLSearchParams({ buy: item.slug })
  if (item.variant_id != null) query.set('size', String(item.variant_id))
  if (item.quantity !== 1) query.set('qty', String(item.quantity))
  return `/checkout?${query}`
}

/**
 * The plant the checkout's address names, or null for the cart's checkout.
 * The address can be typed by anyone, so anything odd is the cart's checkout
 * (or, for a quantity, 1) rather than a request the server would refuse.
 */
export function readBuyNow(search) {
  const slug = search.get('buy')
  if (!slug || !SLUG.test(slug) || slug.length > 160) return null
  const size = search.get('size')
  const variantId = size && /^\d{1,9}$/.test(size) ? Number(size) : null
  const qty = Number(search.get('qty') ?? 1)
  const quantity = Number.isInteger(qty) && qty >= 1 && qty <= MAX_QTY ? qty : 1
  return buyNow(slug, variantId, quantity)
}

/** One more or one fewer, within 1 and the most of one plant an order takes. */
export const stepQuantity = (quantity, by) => Math.min(MAX_QTY, Math.max(1, quantity + by))

export { MAX_QTY }

/** Said under Buy now: how the customer will pay, by how the shop takes payment. */
export function payWords(mode) {
  if (mode === 'payu') return 'Pay securely on PayU, by UPI, card or netbanking.'
  if (mode === 'razorpay') return 'Pay securely with Razorpay.'
  if (mode === 'simulated') return 'A test payment. No real money moves.'
  return 'Nothing is charged now. We confirm your order, then collect the payment.'
}
