/**
 * "Before your first order": what the account page asks a customer to fill in.
 *
 * The server decides what is missing (`profile.missing`, in services/accounts/
 * profile.py) and in which order; this only says how each gap is put to the
 * customer and where on the site it is fixed. A gap the server adds later that
 * this file doesn't know is left out rather than shown without words.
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
  email: {
    title: 'Add and verify your email',
    why: 'Your order confirmation and receipt go there.',
    href: `#${SECTION_IDS.email}`,
  },
  phone: {
    title: 'Add and verify your phone',
    why: 'The courier rings it on the day of delivery.',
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

/** Whether a checklist link stays on the overview (a section) or goes to another page. */
export const isSameSection = (href) => href.startsWith('#')
