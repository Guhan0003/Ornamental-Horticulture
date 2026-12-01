/**
 * The cart, sent to the shop as one WhatsApp message: the way to order for now.
 *
 * A customer who wants three plants would otherwise send three messages, each
 * about one plant, and the shop would have to put them back together. Here the
 * whole cart goes in one message, already typed out, with a total and a link to
 * a page showing every plant's photo.
 *
 * The cart itself (its lines, limits and two homes) is in frontend/src/cart/.
 * This file only writes and reads what is sent, so it can be tested on its own.
 */
import { formatPrice, isSoldOut, plainText, whatsappLink } from './commerce.js'
import { MAX_ITEMS, MAX_QTY, clampQty, totals } from '../cart/lines.js'

// Re-exported: the order page and api/order.js keep in step with these.
export { MAX_ITEMS, MAX_QTY, totals }

/* ---------------- the message ---------------- */

const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/
const trimmed = (origin) => origin.replace(/\/+$/, '')

/**
 * The address of the page that shows this order with a photo of every plant:
 * `/order?p=philodendron-birkin.2,neon-pothos`. Each plant is its address, then a
 * dot and how many when it is more than one. Nothing else goes in the link, so
 * there is nothing private in it and nothing to look up: the page reads the
 * shop's own plant list for the names, photos and prices.
 *
 * A plant's address is only letters, numbers and hyphens, so neither a dot nor a
 * comma can appear inside one. WhatsApp reads that as a link in full, and none of
 * its own formatting marks (`*`, `_`, `~`) is in it.
 */
export function orderUrl(items, origin) {
  const parts = items
    .filter((item) => !isSoldOut(item) && SLUG.test(item.slug))
    .map((item) => (item.qty > 1 ? `${item.slug}.${item.qty}` : item.slug))
  return `${trimmed(origin)}/order?p=${parts.join(',')}`
}

/**
 * The plants an order link names, in the order it names them: [{ slug, qty }].
 *
 * The link is whatever someone typed or was sent, so nothing in it is trusted. A
 * part that is not a plant's address is skipped, a plant named twice counts once,
 * a quantity outside 1–9 is brought back into it, and it stops at the most a list
 * can hold.
 */
export function parseOrder(text) {
  const seen = new Set()
  const order = []

  for (const part of String(text ?? '').split(',')) {
    const [slug, qty = '1', extra] = part.trim().toLowerCase().split('.')
    if (extra !== undefined || !SLUG.test(slug) || slug.length > 160 || seen.has(slug)) continue

    seen.add(slug)
    order.push({ slug, qty: clampQty(qty) })
    if (order.length === MAX_ITEMS) break
  }
  return order
}

/**
 * The whole list as the customer's first message in the chat, so the shop can
 * read it, add it up and answer without asking anything.
 *
 * Written the way a modern WhatsApp message looks: a bold heading, one line a
 * plant with the name in bold, the total in bold, and a few emoji to mark the
 * parts, so it can be read at a glance among a day of other chats. Only the
 * marks WhatsApp itself understands (*bold* and _italic_) are used, so it reads
 * as plain text anywhere else.
 *
 * Given the site's address (`origin`), it ends with one link to a page that shows
 * every plant in the order with its photo, so the shop can see exactly which plants
 * were meant. A message can only carry text, never attached photos, so this is how
 * the pictures get there. WhatsApp also turns that link into a card at the top of
 * the message, showing the first plant's photo and how many plants and what total
 * the order has (see api/order.js). Without an origin the message has no link.
 */
export function listMessage(items, pincode, origin) {
  const live = items.filter((item) => !isSoldOut(item))

  const lines = live.map((item) => {
    const many = item.qty > 1 ? ` × ${item.qty}` : ''
    const size = item.size ? ` (${plainText(item.size)})` : ''
    const price =
      item.price_minor == null
        ? '_price on request_'
        : formatPrice(item.price_minor * item.qty, item.currency)
    const check = item.availability === 'ask' ? ' _(please confirm it is available)_' : ''
    return `🌱 *${plainText(item.name)}*${size}${many} — ${price}${check}`
  })

  const sum = totals(items)
  const message = ['🌿 *My plant order*', '', lines.join('\n'), '']

  if (sum.priced > 0) {
    message.push(
      sum.unpriced > 0
        ? `🧾 *Total so far: ${formatPrice(sum.total, sum.currency)}* _(plus ${sum.unpriced} on request)_`
        : `🧾 *Total: ${formatPrice(sum.total, sum.currency)}*`,
    )
  }
  if (pincode) message.push(`📍 Delivery pincode: ${pincode}`)

  if (origin && live.length > 0) {
    message.push('', '📸 *See every plant with its photo*', orderUrl(live, origin))
  }

  message.push('', 'Please confirm availability. Thank you! 🙏')
  return message.join('\n')
}

/**
 * The send button: where it goes and what it says. Null when there is nothing
 * that can be sent, or the shop has no WhatsApp number (set in the dashboard's Settings).
 */
export function listAction(items, pincode, origin) {
  const sum = totals(items)
  if (sum.plants === 0) return null

  const href = whatsappLink(listMessage(items, pincode, origin))
  if (!href) return null

  return { label: 'Send my list on WhatsApp', href, plants: sum.plants }
}
