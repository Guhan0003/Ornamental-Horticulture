/**
 * "Before your first order": what the account page asks a customer to fill in.
 *
 * The server decides what is missing (`profile.missing`, in services/accounts/
 * profile.py) and in which order; this only says how each gap is put to the
 * customer and where on the site it is fixed. A gap the server adds later that
 * this file doesn't know is left out rather than shown without words.
 *
 * An email is not on it: to order, only a verified mobile is needed (the courier
 * rings it). An email is optional; confirmations go to it once it is verified,
 * and every order is on the account page either way.
 */

/** The overview's sections each item links to. AccountOverview gives them these ids. */
export const SECTION_IDS = Object.freeze({
  name: 'account-name',
  email: 'account-email',
  phone: 'account-phone',
})

/**
 * After adding a first address from the checklist, the customer comes back to the
 * checklist to see what is left, not to the address list.
 */
export const FIRST_ADDRESS_HREF = `/account/addresses/new?next=${encodeURIComponent('/account')}`

const ITEMS = {
  name: {
    title: 'Add your name',
    why: 'So the courier knows who the plants are for.',
    href: `#${SECTION_IDS.name}`,
  },
  phone: {
    // Required to order (profile.ensure_can_order on the server), whichever way
    // the customer signed up.
    title: 'Add and verify your mobile number',
    why: 'Needed to place an order: the courier rings it on the day of delivery.',
    href: `#${SECTION_IDS.phone}`,
  },
  address: {
    title: 'Add a delivery address',
    why: 'Where your plants will go.',
    href: FIRST_ADDRESS_HREF,
  },
}

/** Every step the checklist can show, in the order the server lists them. */
export const STEPS = Object.freeze(Object.keys(ITEMS))

/**
 * The checklist for a profile: `{items, done, total}`, or null when nothing is
 * left to do and the checklist should not be shown at all.
 */
export function checklist(profile) {
  if (!profile || profile.ready_to_order) return null
  const missing = Array.isArray(profile.missing) ? profile.missing : []
  const items = missing
    .filter((key, index) => key in ITEMS && missing.indexOf(key) === index)
    .map((key) => ({ key, ...ITEMS[key] }))
  // `ready_to_order` false with nothing we can name: better no checklist than an empty one.
  if (!items.length) return null
  return { items, done: STEPS.length - items.length, total: STEPS.length }
}

/**
 * The email or phone a checklist item (or a link elsewhere) is about, or null.
 * Following one of these opens that contact's add-and-verify box (ContactSection
 * listens for OPEN_CONTACT_EVENT), and so does arriving at /account with its #anchor.
 * The checklist itself only ever asks for the phone.
 */
export const contactChannel = (key) => (key === 'email' || key === 'phone' ? key : null)

export const OPEN_CONTACT_EVENT = 'stomatalworld:open-contact'

/** The contact an address's #anchor names (`#account-phone` → 'phone'), or null. */
export function contactForHash(hash) {
  const id = String(hash ?? '').replace(/^#/, '')
  return id === SECTION_IDS.email ? 'email' : id === SECTION_IDS.phone ? 'phone' : null
}

/** Whether a checklist link stays on the overview (a section) or goes to another page. */
export const isSameSection = (href) => href.startsWith('#')
