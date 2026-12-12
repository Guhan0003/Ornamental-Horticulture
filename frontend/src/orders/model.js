/**
 * Checkout and orders: the rules behind the pages, as plain functions so they
 * are tested without a browser (model.test.js).
 *
 * The server decides everything that matters (app/services/orders/): prices,
 * what can be ordered, what a status means. This only turns its answers into
 * words, times in India, and what the page should do next.
 */
import { formatPrice } from '../lib/commerce.js'

/* ---------------- times ---------------- */

/**
 * A time from the server. Postgres sends "…+00:00"; a local SQLite database
 * sends no zone at all, and that is UTC too.
 */
export function parseServerTime(value) {
  if (!value) return null
  const text = String(value)
  const zoned = /([zZ]|[+-]\d\d:?\d\d)$/.test(text) ? text : `${text}Z`
  const time = new Date(zoned)
  return Number.isNaN(time.getTime()) ? null : time
}

const IST = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  hour: 'numeric',
  minute: '2-digit',
  hour12: true,
})

/** "2 Dec 2026, 10:42 am", in India, whatever the phone's own clock is set to. */
export function formatIST(value) {
  const time = parseServerTime(value)
  if (!time) return ''
  const part = Object.fromEntries(IST.formatToParts(time).map(({ type, value: text }) => [type, text]))
  return `${part.day} ${part.month} ${part.year}, ${part.hour}:${part.minute} ${String(part.dayPeriod).toLowerCase()}`
}

/** Whole seconds from `now` until the server's `deadline`; 0 once it has passed. */
export function secondsUntil(deadline, now = Date.now()) {
  const time = parseServerTime(deadline)
  if (!time) return 0
  return Math.max(0, Math.ceil((time.getTime() - now) / 1000))
}

/** 125 → "2:05". */
export function formatCountdown(seconds) {
  const s = Math.max(0, Math.floor(seconds))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/* ---------------- words ---------------- */

/**
 * The customer's words for a status. The shop's own steps (noted, at the
 * nursery) are "Ordered" to the customer; the server already sends them as
 * placed, and these words say the same should one ever arrive. "shipped" is the
 * order leaving the nursery for the door: Shipped and Out for delivery at once.
 */
export const STATUS_WORDS = Object.freeze({
  awaiting_payment: 'Waiting for payment',
  placed: 'Ordered',
  confirmed: 'Ordered',
  packed: 'Ordered',
  shipped: 'Out for delivery',
  delivered: 'Delivered',
  cancelled: 'Cancelled',
})

export const PAYMENT_WORDS = Object.freeze({
  due: 'Pay on confirmation',
  pending: 'Waiting for payment',
  paid: 'Paid',
  failed: 'Payment failed',
  refunded: 'Refunded',
})

export const statusWords = (status) => STATUS_WORDS[status] ?? status
export const paymentWords = (status) => PAYMENT_WORDS[status] ?? status

/** An order's payment in words: a cancelled order is no longer waiting for one. */
export function orderPaymentWords(order) {
  if (order.status === 'cancelled' && ['pending', 'failed', 'due'].includes(order.payment_status)) return 'Not paid'
  return paymentWords(order.payment_status)
}

/** One timeline row's words: the status, or what happened to the payment. */
export function eventWords(event, previous = null) {
  if (previous && previous.status === event.status && event.payment_status !== previous.payment_status) {
    if (event.payment_status === 'failed') return 'Payment failed'
    if (event.payment_status === 'pending') return 'Trying the payment again'
    if (event.payment_status === 'paid') return 'Payment received'
  }
  if (event.status === 'placed' && event.payment_status === 'paid' && previous?.status === 'awaiting_payment') {
    return 'Payment received · Ordered'
  }
  if (!previous && event.status === 'awaiting_payment') return 'Order started · Waiting for payment'
  if (event.status === 'shipped') return 'Shipped · Out for delivery'
  return statusWords(event.status)
}

/**
 * The four steps the customer sees, like any shop's tracker. The order is
 * Ordered until it leaves the nursery; leaving lights Shipped and Out for
 * delivery together (the nursery takes it to the door itself), so both carry
 * the same time.
 */
export const STEPS = Object.freeze(['ordered', 'shipped', 'out', 'delivered'])
const STEP_LABEL = { ordered: 'Ordered', shipped: 'Shipped', out: 'Out for delivery', delivered: 'Delivered' }
const STAMPS = { ordered: 'placed_at', shipped: 'shipped_at', out: 'shipped_at', delivered: 'delivered_at' }
// How far each status has got: the last step it lights.
const REACHED = { placed: 0, confirmed: 0, packed: 0, shipped: 2, delivered: 3 }

/**
 * The order's journey as steps to draw: each `{key, label, done, current, at}`.
 * An order waiting for payment has placed nothing yet; a cancelled one shows the
 * steps it reached.
 */
export function progressSteps(order) {
  const cancelled = order.status === 'cancelled'
  // An order cancelled while it waited for its payment was never placed.
  const placed =
    order.status !== 'awaiting_payment' && (!cancelled || ['due', 'paid', 'refunded'].includes(order.payment_status))
  const reached = REACHED[order.status] ?? -1
  return STEPS.map((key, index) => {
    const at = key === 'ordered' ? (placed ? order.placed_at : null) : (order[STAMPS[key]] ?? null)
    const done = cancelled ? Boolean(at) : index <= reached
    return { key, label: STEP_LABEL[key], done, current: !cancelled && index === reached, at: done ? at : null }
  })
}

/* ---------------- money ---------------- */

export const money = (minor, currency = 'INR') => formatPrice(minor ?? 0, currency)

/** "2 plants · 3 pieces"-style line for a list row: "Peace Lily and 2 more". */
export function itemsLine(summary) {
  const name = summary.first_item_name || 'Your plants'
  return summary.more_count > 0 ? `${name} and ${summary.more_count} more` : name
}

/* ---------------- placing the order ---------------- */

export const ATTEMPT_KEY = 'stomatalworld.checkoutAttempt'

/**
 * What one checkout attempt is: the address and every line at its price. The
 * same attempt sent twice (a retry after the connection dropped) must carry the
 * same idempotency key, so the server returns the order it already made rather
 * than a second one; a different cart, price or address is a new attempt.
 */
export function attemptFingerprint(preview, addressId) {
  const lines = (preview?.lines ?? []).map((line) => `${line.variant_id}x${line.quantity}@${line.unit_price_minor}`)
  return `${addressId ?? ''}|${preview?.total_minor ?? ''}|${lines.join(',')}`
}

const newId = () =>
  globalThis.crypto?.randomUUID?.() ??
  `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}-${Math.random().toString(36).slice(2, 12)}`

/**
 * The idempotency key for this attempt: the one kept for the same fingerprint, or
 * a new one, remembered in `storage` (sessionStorage) so a reload keeps it.
 */
export function attemptKey(storage, fingerprint, makeId = newId) {
  try {
    const kept = JSON.parse(storage?.getItem(ATTEMPT_KEY) ?? 'null')
    if (kept && kept.fingerprint === fingerprint && typeof kept.key === 'string') return kept.key
  } catch {
    /* unreadable: start a new attempt */
  }
  const key = makeId()
  try {
    storage?.setItem(ATTEMPT_KEY, JSON.stringify({ fingerprint, key }))
  } catch {
    /* private mode: the key lasts as long as the page */
  }
  return key
}

export function forgetAttempt(storage) {
  try {
    storage?.removeItem(ATTEMPT_KEY)
  } catch {
    /* nothing kept */
  }
}

/** Which part of the checkout page each blocker sends the customer to. */
export const BLOCKER_SECTION = Object.freeze({
  name_required: 'name',
  phone_required: 'contact',
  email_required: 'contact',
  address_required: 'address',
  cart_empty: 'review',
  cart_problems: 'review',
})

/** The first section that still needs the customer, or null when none does. */
export const firstBlockedSection = (blockers = []) =>
  blockers.map((blocker) => BLOCKER_SECTION[blocker]).find(Boolean) ?? null

/**
 * What the page does after "Place order" is refused. `{kind, preview?, message}`:
 *
 *   price_changed   show the new totals and ask again (preview is the fresh one)
 *   cart_problems   mark the lines (preview is the fresh one)
 *   cart_empty      the cart emptied meanwhile (another tab ordered it)
 *   contact / name / address  open that section (contact: the mobile or email to prove)
 *   address_gone    the chosen address was deleted: choose again
 *   error           anything else: say it, keep everything as it is
 */
export function placeRefusal(error) {
  const detail = error?.detail ?? {}
  const message = error?.message || 'Something went wrong. Please try again.'
  switch (error?.code) {
    case 'price_changed':
      return { kind: 'price_changed', preview: detail.preview ?? null, message }
    case 'cart_problems':
      return { kind: 'cart_problems', preview: detail.preview ?? null, message }
    case 'cart_empty':
      return { kind: 'cart_empty', message }
    // Buy now's plant, gone from the shop meanwhile. A 404 too, but not the address's.
    case 'plant_unavailable':
      return { kind: 'error', message }
    case 'phone_required':
    case 'email_required':
      return { kind: 'contact', message }
    case 'not_ready_to_order': {
      const missing = detail.missing ?? []
      const kind = missing.includes('name')
        ? 'name'
        : missing.includes('phone') || missing.includes('email')
          ? 'contact'
          : 'address'
      return { kind, message }
    }
    default:
      if (error?.status === 404) return { kind: 'address_gone', message: 'That address is no longer saved. Choose another.' }
      return { kind: 'error', message }
  }
}

/** Where to go once the order is placed: pay for it, or see it. */
export const afterPlacing = (order) =>
  order.status === 'awaiting_payment' && order.can_pay ? `/orders/${order.public_id}/pay` : `/orders/${order.public_id}`

/** How the review's lines differ from before: the lines whose price went up or down. */
export function changedPrices(before, after) {
  const old = new Map((before?.lines ?? []).map((line) => [line.variant_id, line.unit_price_minor]))
  return (after?.lines ?? []).filter((line) => old.has(line.variant_id) && old.get(line.variant_id) !== line.unit_price_minor)
}

/* ---------------- after the order ---------------- */

/** The WhatsApp message for "Need help?": the number is all the shop needs. */
export const helpMessage = (order) => `Hi! I need help with my order ${order.number}.`

/** A plain-words line under the order's heading. */
export function orderHeadline(order) {
  if (order.status === 'cancelled') return 'This order was cancelled.'
  if (order.status === 'awaiting_payment') {
    return order.payment_status === 'failed' ? 'The payment didn’t go through. You can try again.' : 'Waiting for your payment.'
  }
  if (order.status === 'delivered') return 'Delivered. Enjoy your plants!'
  if (order.status === 'shipped') return 'Your plants are on their way to you.'
  if (order.payment_status === 'due') return 'We’ll confirm your order and the delivery charges, then collect the payment.'
  return 'We’ve got your order and are getting your plants ready.'
}

/**
 * What the order page says when PayU sends the customer back to it. Read from
 * the order as the server has it, never from anything in the address.
 */
/** Still awaiting a payment that hasn't failed: the one PayU may yet report. */
export function waitingForPayment(order) {
  return order.status === 'awaiting_payment' && order.payment_status !== 'failed'
}

export function returnNotice(order) {
  if (order.payment_status === 'paid') {
    return order.status === 'cancelled'
      ? 'Your payment arrived after this order was cancelled, so we’ll refund it. Message us on WhatsApp if you have questions.'
      : `Payment received · ${order.number}`
  }
  if (order.payment_status === 'failed') return 'Your payment didn’t go through. Nothing was charged. You can try again.'
  if (order.status === 'cancelled') return 'This order was cancelled before the payment went through.'
  return 'We haven’t had word of your payment yet. If money left your account, it will show here shortly.'
}

/** Said when the order page has stopped checking and PayU still hasn't told us. */
export const STILL_NO_WORD =
  'PayU still hasn’t told us about this payment. If money left your account, please don’t pay again: message us on WhatsApp and we’ll check it for you.'
