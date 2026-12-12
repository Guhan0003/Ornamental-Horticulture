/**
 * The Orders screen's plain logic, kept apart from React so it can be tested
 * with `node --test`: India time and days, rupees from paise, which orders go
 * under "Still unseen" and "Today", the stage track and its one button, which
 * orders are new since the last look, and the words for notices, confirm
 * dialogs, the history and the WhatsApp message.
 *
 * The server decides each order's stage and its next step (`stage`,
 * `shop_next`, services/orders/views.py); this only puts words to them.
 *
 * Every time and day here is India's (IST, UTC+05:30 all year, no summer
 * time), whatever the phone's own time zone, so it is worked out by hand
 * rather than trusting the browser's.
 */

const IST_OFFSET_MS = (5 * 60 + 30) * 60 * 1000
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/* ---------------- time, in India ---------------- */

/**
 * Milliseconds since 1970 for a time from the API. The server's times are UTC;
 * one without a zone (SQLite in development drops it) is read as UTC too, never
 * as the phone's local time.
 */
export function toMs(iso) {
  if (iso == null) return NaN
  if (typeof iso === 'number') return iso
  let text = String(iso).trim().replace(' ', 'T')
  // Microseconds to milliseconds: not every browser reads six digits.
  text = text.replace(/(\.\d{3})\d+/, '$1')
  if (!/(Z|[+-]\d\d:?\d\d)$/i.test(text)) text += 'Z'
  return Date.parse(text)
}

/** The wall clock in India at that moment, as UTC fields of a shifted Date. */
const indiaClock = (iso) => new Date(toMs(iso) + IST_OFFSET_MS)

const pad = (n) => String(n).padStart(2, '0')

/** The India date of a moment, as YYYY-MM-DD (what the API's `day` takes). */
export function indiaDay(iso) {
  const d = indiaClock(iso)
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`
}

/** Today in India, as YYYY-MM-DD. */
export const todayInIndia = (now = Date.now()) => indiaDay(now)

/** "3:42 pm", in India. */
export function indiaTime(iso) {
  const d = indiaClock(iso)
  const hours = d.getUTCHours()
  const twelve = hours % 12 === 0 ? 12 : hours % 12
  return `${twelve}:${pad(d.getUTCMinutes())} ${hours < 12 ? 'am' : 'pm'}`
}

/** "3 Dec" for a YYYY-MM-DD day. */
export function dayLabel(day) {
  const [, month, date] = String(day).split('-').map(Number)
  return `${date} ${MONTHS[month - 1]}`
}

/** "3 Dec 2026, 3:42 pm" for a moment, in India. */
export function indiaWhen(iso) {
  const day = indiaDay(iso)
  return `${dayLabel(day)} ${day.slice(0, 4)}, ${indiaTime(iso)}`
}

/** The day before a YYYY-MM-DD day. */
export function dayBefore(day) {
  const [year, month, date] = day.split('-').map(Number)
  const d = new Date(Date.UTC(year, month - 1, date - 1))
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`
}

/* ---------------- money ---------------- */

/** 1234567 -> "12,34,567": the last three digits, then twos, as India writes it. */
function indianGroups(digits) {
  if (digits.length <= 3) return digits
  const head = digits.slice(0, -3)
  const tail = digits.slice(-3)
  return `${head.replace(/\B(?=(\d{2})+$)/g, ',')},${tail}`
}

/**
 * Paise as rupees: 92800 -> "₹928", 10970000 -> "₹1,09,700", 39950 -> "₹399.50".
 * Integers only, start to finish: no division that could leave a fraction.
 */
export function formatRupees(minor) {
  if (minor == null || !Number.isInteger(minor)) return ''
  const sign = minor < 0 ? '−' : ''
  const whole = Math.abs(minor)
  const paise = whole % 100
  const rupees = String((whole - paise) / 100)
  return `${sign}₹${indianGroups(rupees)}${paise ? `.${pad(paise)}` : ''}`
}

/* ---------------- words ---------------- */

export const plantCount = (n) => `${n} ${n === 1 ? 'plant' : 'plants'}`
export const orderCount = (n) => `${n} ${n === 1 ? 'order' : 'orders'}`

/** The first word of a name, for a greeting. "there" when there is none. */
export function firstName(name) {
  const first = String(name ?? '').trim().split(/\s+/)[0]
  return first || 'there'
}

/** The stages the shop sees, in order, and what each is called. */
export const TRACK = ['paid', 'noted', 'nursery', 'out', 'delivered']
export const STAGE_LABEL = {
  awaiting: 'Waiting for payment',
  paid: 'Paid',
  noted: 'Noted',
  nursery: 'At nursery',
  out: 'Out from nursery',
  delivered: 'Delivered',
  cancelled: 'Cancelled',
}

/** The one button's words, from the status the server says comes next. */
export const BUTTON_LABEL = {
  confirmed: 'Noted',
  packed: 'At nursery',
  shipped: 'Out from nursery',
  delivered: 'Delivered',
}
export const buttonLabel = (shopNext) => BUTTON_LABEL[shopNext] ?? null

/** An order the shop hasn't noted yet: the dot, the count, "Still unseen". */
export const isUnseen = (order) => order.stage === 'paid'

/** Paid — Noted — At nursery — Out from nursery — Delivered: done, current, or to come. */
export function stageTrack(stage) {
  const at = TRACK.indexOf(stage)
  return TRACK.map((key, index) => ({
    key,
    label: STAGE_LABEL[key],
    state: at < 0 ? 'todo' : index < at ? 'done' : index === at ? 'current' : 'todo',
  }))
}

/** Who did something, as the history says it. */
export const ACTOR_LABEL = { payment: 'payment', admin: 'shop', customer: 'customer', system: 'system' }

const STATUS_DONE = {
  awaiting_payment: 'Order started, waiting for payment',
  placed: 'Order placed',
  confirmed: 'Noted',
  packed: 'At nursery',
  shipped: 'Out from nursery',
  delivered: 'Delivered',
  cancelled: 'Cancelled',
}
const PAYMENT_DONE = {
  paid: 'Payment received',
  failed: 'Payment failed',
  refunded: 'Refunded',
  due: 'Payment to collect',
  pending: 'Waiting for payment',
}

/** One line of the history: what happened. */
export function eventText(event) {
  if (event.from_status == null) return STATUS_DONE[event.to_status] ?? event.to_status
  if (event.from_status === event.to_status) {
    return PAYMENT_DONE[event.payment_status] ?? 'Payment changed'
  }
  if (event.to_status === 'placed' && event.payment_status === 'paid') return 'Paid, order placed'
  return STATUS_DONE[event.to_status] ?? event.to_status
}

/** "New order · Priya Sharma · ₹928 · 2 plants" */
export const noticeText = (order) =>
  `New order · ${order.contact_name} · ${formatRupees(order.total_minor)} · ${plantCount(order.item_count)}`

/* ---------------- the lists ---------------- */

const newestFirst = (a, b) => toMs(b.placed_at) - toMs(a.placed_at)

/**
 * The two lists at the top of the screen: unseen orders from earlier days, so
 * none is lost overnight, and today's, newest first. An order is in one only.
 */
export function groupBoard(todayRows, unseenRows, today) {
  const todays = [...todayRows].filter((row) => indiaDay(row.placed_at) === today).sort(newestFirst)
  const onToday = new Set(todays.map((row) => row.public_id))
  const stillUnseen = unseenRows
    .filter((row) => !onToday.has(row.public_id) && indiaDay(row.placed_at) < today && isUnseen(row))
    .sort(newestFirst)
  return { stillUnseen, today: todays }
}

/**
 * Which orders are new since the last look, to raise a notice for. `known` is
 * every order already on screen; the first look (`primed` false) only learns
 * them, so opening the page never announces what was already there. An order
 * still awaiting payment isn't announced, and is not remembered either, so it
 * is announced once it is paid.
 */
export function detectNew(known, rows, primed) {
  const next = new Set(known)
  const fresh = []
  for (const row of rows) {
    if (row.stage === 'awaiting' || next.has(row.public_id)) continue
    next.add(row.public_id)
    if (primed) fresh.push(row)
  }
  return { fresh, known: next }
}

/** A search starts at two characters. */
export const searchTerm = (text) => {
  const q = String(text ?? '').trim()
  return q.length >= 2 ? q : ''
}

/** The pick list's heading: "8 plants from 4 orders". */
export function pickSummary(list) {
  if (!list || list.total_plants === 0) return 'Nothing to pack'
  return `${plantCount(list.total_plants)} from ${orderCount(list.total_orders)}`
}

/** The delivery address as lines, blanks left out. */
export function addressLines(order) {
  return [
    order.line1,
    order.line2,
    order.landmark ? `Near ${order.landmark}` : '',
    [order.city, order.district && order.district !== order.city ? order.district : ''].filter(Boolean).join(', '),
    [order.state, order.pincode].filter(Boolean).join(' '),
  ].filter((line) => line && line.trim())
}

/* ---------------- asking first ---------------- */

/** Each step's question, asked before the button does anything. */
const STEP_ASK = {
  confirmed: { title: (number) => `Mark ${number} as noted?`, yes: 'Yes, noted' },
  packed: { title: (number) => `Has ${number} reached the nursery?`, yes: 'Yes, at nursery' },
  shipped: { title: (number) => `Has ${number} left the nursery?`, yes: 'Yes, out from nursery' },
  delivered: { title: (number) => `Was ${number} delivered?`, yes: 'Yes, delivered' },
}

/** The stage each stored status is shown as (the server's views.STAGES). */
export const STATUS_STAGE = {
  awaiting_payment: 'awaiting',
  placed: 'paid',
  confirmed: 'noted',
  packed: 'nursery',
  shipped: 'out',
  delivered: 'delivered',
  cancelled: 'cancelled',
}
export const stageOf = (status) => STAGE_LABEL[STATUS_STAGE[status]] ?? status

/**
 * The confirm dialog's words for one of the shop's buttons: `to` is the status
 * the button sends, or "paid" for Mark paid, or "cancelled". With `back`, it is
 * the step back that undoes a press.
 */
export function confirmText(order, to, { back = false } = {}) {
  const who = `${order.contact_name} · ${plantCount(order.item_count)}`
  if (back) {
    return {
      title: `Move ${order.number} back to ${stageOf(to)}?`,
      detail: `${who} · now ${STAGE_LABEL[order.stage] ?? order.stage}. The step is undone.`,
      yes: `Yes, back to ${stageOf(to)}`,
      no: 'Not now',
    }
  }
  if (to === 'cancelled') {
    return {
      title: `Cancel ${order.number}?`,
      detail: `${who}. This can’t be undone.`,
      yes: 'Yes, cancel order',
      no: 'Not now',
    }
  }
  if (to === 'paid') {
    return {
      title: `Mark ${order.number} as paid?`,
      detail: `${who} · ${formatRupees(order.total_minor)} collected by the shop`,
      yes: 'Yes, mark paid',
      no: 'Not now',
    }
  }
  const ask = STEP_ASK[to]
  if (!ask) return { title: `Move ${order.number} on?`, detail: who, yes: 'Yes', no: 'Not now' }
  return { title: ask.title(order.number), detail: who, yes: ask.yes, no: 'Not now' }
}

/* ---------------- Select: many at once ---------------- */

/**
 * What "Move one step forward" would do to the selected orders: the moves to
 * send (each one's next step, from where the screen shows it), grouped for the
 * question ("2 orders · Noted → At nursery"), and how many have no step to take
 * (delivered, cancelled, waiting for payment), which are left as they are.
 */
export function bulkPlan(rows) {
  const moves = []
  const groups = new Map()
  let stuck = 0
  for (const row of rows) {
    if (!row.shop_next) {
      stuck += 1
      continue
    }
    moves.push({ public_id: row.public_id, from_status: row.status, to: row.shop_next })
    const key = `${row.stage}>${row.shop_next}`
    const group = groups.get(key) ?? { from: STAGE_LABEL[row.stage] ?? row.stage, to: stageOf(row.shop_next), count: 0 }
    group.count += 1
    groups.set(key, group)
  }
  return { moves, groups: [...groups.values()], stuck }
}

/** The question before moving many: a title, and a line per group. */
export function bulkText(plan) {
  const lines = plan.groups.map((group) => `${orderCount(group.count)} · ${group.from} → ${group.to}`)
  if (plan.stuck > 0) lines.push(`${orderCount(plan.stuck)} with no next step, left as they are`)
  return {
    title: `Move ${orderCount(plan.moves.length)} one step forward?`,
    detail: 'Each goes to its next stage only.',
    lines,
    yes: 'Yes, move them',
    no: 'Not now',
  }
}

/** After moving many: "Moved 3 orders." and, for each one refused, why. */
export function bulkResultText(result) {
  const moved = result.moved.length
  return {
    head: moved ? `Moved ${orderCount(moved)} one step forward.` : 'Nothing was moved.',
    refused: result.refused.map((r) => `${r.number ?? 'An order'}: ${r.message}`),
  }
}

/* ---------------- WhatsApp ---------------- */

/** The ready message for the customer, by stage. */
export function whatsappMessage(order) {
  const hi = `Hi ${firstName(order.contact_name)}`
  switch (order.stage) {
    case 'paid':
    case 'noted':
      return `${hi}, thank you for your order ${order.number} from StomatalWorld. We are getting your plants ready.`
    case 'nursery':
      return `${hi}, the plants for your StomatalWorld order ${order.number} are ready at our nursery.`
    case 'out':
      return `${hi}, your StomatalWorld order ${order.number} is on its way to you.`
    case 'delivered':
      return `${hi}, your StomatalWorld order ${order.number} has been delivered. We hope you love your plants!`
    default:
      return `${hi}, this is StomatalWorld about your order ${order.number}.`
  }
}

/** The message that asks a customer how their plants are, with the page to rate them on. */
export function reviewMessage(order, site) {
  return (
    `Hi ${firstName(order.contact_name)}, how are your new plants from StomatalWorld? ` +
    `Your review helps us and other plant lovers: ${site}/orders/${order.public_id}`
  )
}

/**
 * A wa.me link that opens a chat with the customer, `message` (the order's stage
 * decides it, unless given) typed in and not sent. Null when the phone is too
 * short to be a real number.
 */
export function whatsappLink(order, message = whatsappMessage(order)) {
  const digits = String(order.contact_phone ?? '').replace(/\D/g, '')
  if (digits.length < 10) return null
  return `https://wa.me/${digits}?text=${encodeURIComponent(message)}`
}

/**
 * A phone as India reads it: "+919876543210" -> "98765 43210". Any other
 * country's number, or one that isn't a number, is shown as it was stored.
 */
export function formatPhone(phone) {
  const text = String(phone ?? '').trim()
  const match = /^\+91(\d{5})(\d{5})$/.exec(text)
  return match ? `${match[1]} ${match[2]}` : text
}

/** "tel:+919876543210" */
export const telLink = (phone) => `tel:${String(phone ?? '').replace(/[^\d+]/g, '')}`
