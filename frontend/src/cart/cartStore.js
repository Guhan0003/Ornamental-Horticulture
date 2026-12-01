/**
 * The cart: what a shopper means to buy, on the phone for a guest and on the
 * server once signed in (see synced.js for how the two meet).
 *
 * Every button that says "in your cart", the pill and the sheet read the one
 * store made here, so they cannot disagree. The rules for a line are in
 * lines.js; this decides where a change goes and what the customer is told.
 *
 * Adding a plant when signed in goes through the merge endpoint with one entry:
 * the merge is the server's "add this many of a plant", and it accepts a plant
 * without a size (meaning its default), which is all a plant card knows.
 * Changing a quantity and removing a line go to the line's own address, by the
 * size id the server gave it; both are safe to repeat.
 */
import {
  MAX_ITEMS,
  MAX_QTY,
  addLine,
  addRefusal,
  clampQty,
  guestView,
  hasLine,
  removeLine,
  refreshLines,
  serverLine,
  serverView,
  setLineQty,
  snapshot,
  toMergeItem,
  variantOf,
} from './lines.js'
import { createSyncedStore, reason } from './synced.js'

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`

export const FULL = `Your cart can hold up to ${MAX_ITEMS} plants. Remove one to add another.`

const SKIPPED = {
  not_found: 'is no longer in the shop',
  size_not_found: 'is no longer sold in that size',
  cart_full: `did not fit: a cart holds up to ${MAX_ITEMS} plants`,
}

/** What the merge at sign-in did, in a sentence, or null when there is nothing to say. */
export function mergeMessage(local, answer) {
  const skipped = answer?.skipped ?? []
  const names = new Map(local.map((line) => [line.slug, line.name]))
  const added = local.length - new Set(skipped.map((entry) => entry.slug)).size
  const parts = []
  if (added > 0) parts.push(`${plural(added, 'plant')} from this phone ${added === 1 ? 'is' : 'are'} in your cart now.`)
  for (const entry of skipped) {
    parts.push(`${names.get(entry.slug) ?? entry.slug} ${SKIPPED[entry.reason] ?? 'could not be added'}.`)
  }
  const notices = (answer?.notices ?? []).map((notice) => notice.message)
  return [...parts, ...notices].join(' ') || null
}

/** The server's notes on a change it made that was not asked for (a quantity brought down to the stock). */
const noticeOf = (cart) => (cart?.notices ?? []).map((notice) => notice.message).join(' ') || null

/**
 * @param {object} deps  see createSyncedStore: box, session, loadRemote, locks
 */
export function createCartStore({ box, session, loadRemote, locks = null }) {
  const core = createSyncedStore({
    box,
    session,
    loadRemote,
    locks,
    lockName: 'stomatalworld-cart-merge',
    fromLocal: (lines) => lines.map(guestView),
    fromServer: serverView,
    fetchServer: (remote) => remote.getCart(),
    async mergeLocal(remote, local) {
      const answer = await remote.mergeCart(local.map(toMergeItem))
      return { server: answer, message: mergeMessage(local, answer) }
    },
    noticeOf,
    loadFailed: 'Could not load your cart. Check your connection and try again.',
  })
  core.set({ open: false })

  const signedIn = () => core.getState().mode === 'account'
  const lines = () => core.getState().items

  /** Add one of a plant, in the chosen size (null: its default). Says what happened. */
  function add(plant, size = null) {
    const name = plant.common_name
    const refusal = addRefusal(lines(), plant, size)
    if (refusal === 'present') return
    if (refusal === 'sold_out') return core.say(`${name} is sold out.`, 'error')
    if (refusal === 'full') return core.say(FULL, 'error')

    if (!signedIn()) {
      core.changeLocal((local) => addLine(local, plant, size))
    } else {
      const variantId = variantOf(size)
      core.push({
        apply: (items) =>
          hasLine(items, plant.slug, variantId) ? items : [...items, { ...guestView({ ...snapshot(plant, size), qty: 1 }), pending: true }],
        async send(remote) {
          const answer = await remote.mergeCart([{ slug: plant.slug, variant_id: variantId, quantity: 1 }])
          const skipped = answer.skipped?.find((entry) => entry.slug === plant.slug)
          if (skipped) throw new Error(`${name} ${SKIPPED[skipped.reason] ?? 'could not be added'}.`)
          return answer
        },
        failed: (error) => `Could not add ${name}. ${reason(error)}`,
      })
    }
    core.say(`${name} added to your cart.`, 'done')
  }

  /** Have this many of a line: 1–9 (anything else is brought into range). */
  function setQty(line, qty) {
    const wanted = clampQty(qty)
    if (wanted === line.qty) return
    if (!signedIn()) {
      core.changeLocal((local) => setLineQty(local, line.slug, line.variant_id, wanted))
      return
    }
    core.push({
      apply: (items) => setLineQty(items, line.slug, line.variant_id, wanted),
      async send(remote, cart) {
        const target = serverLine(cart, line.slug, line.variant_id)
        if (!target) throw new Error(`${line.name} is no longer in your cart.`)
        return remote.setCartQuantity(target.server_id, wanted)
      },
      failed: (error) => `Could not change ${line.name}. ${reason(error)}`,
    })
  }

  function remove(line) {
    if (!signedIn()) {
      core.changeLocal((local) => removeLine(local, line.slug, line.variant_id))
    } else {
      core.push({
        apply: (items) => removeLine(items, line.slug, line.variant_id),
        async send(remote, cart) {
          const target = serverLine(cart, line.slug, line.variant_id)
          // Already gone, from another device: nothing to send.
          return target ? remote.removeFromCart(target.server_id) : cart
        },
        failed: (error) => `Could not remove ${line.name}. ${reason(error)}`,
      })
    }
    core.say(`${line.name} removed from your cart.`, 'done')
  }

  function clear() {
    if (!signedIn()) {
      core.changeLocal(() => [])
    } else {
      core.push({
        apply: () => [],
        send: (remote) => remote.clearCart(),
        failed: (error) => `Could not empty your cart. ${reason(error)}`,
      })
    }
    core.say('Your cart is empty.', 'done')
  }

  /**
   * The cart is being looked at: bring prices and stock up to date. A guest's
   * from the shop's plant list (`plants`, may be null when it could not load);
   * a signed-in customer's from the server.
   */
  function refresh(plants) {
    if (signedIn()) return core.reload()
    core.changeLocal((local) => refreshLines(local, plants))
    return Promise.resolve()
  }

  return {
    getState: core.getState,
    subscribe: core.subscribe,
    add,
    setQty,
    remove,
    clear,
    refresh,
    localChanged: core.localChanged,
    dismiss: core.dismiss,
    say: core.say,
    open() {
      if (!core.getState().open) core.set({ open: true })
    },
    close() {
      if (core.getState().open) core.set({ open: false })
    },
  }
}

export { MAX_ITEMS, MAX_QTY }
