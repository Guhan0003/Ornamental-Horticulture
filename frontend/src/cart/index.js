/**
 * The shop's one cart and one list of saved plants, wired to this browser:
 * localStorage for a guest, the session (account/session.js) to know who is
 * signed in, and the account client for the server, which is loaded only once
 * someone has signed in, so a guest's download carries none of it.
 *
 * Components read them through the hooks below.
 */
import { useSyncExternalStore } from 'react'
import * as session from '../account/session.js'
import { createCartStore } from './cartStore.js'
import { MAX_ITEMS, hasLine } from './lines.js'
import { createSavedStore } from './savedStore.js'
import { CART_KEY, LEGACY_LIST_KEY, SAVED_KEY, cartBox, savedBox } from './storage.js'

const storage = (() => {
  try {
    return globalThis.localStorage ?? null
  } catch {
    return null
  }
})()

// With no storage at all (switched off), lists last for this visit only.
const memory = () => {
  const map = new Map()
  return { getItem: (key) => map.get(key) ?? null, setItem: (key, value) => map.set(key, value), removeItem: (key) => map.delete(key) }
}

const loadRemote = () => import('../account/accountApi.js')
const locks = globalThis.navigator?.locks ?? null

export const cart = createCartStore({ box: cartBox(storage ?? memory()), session, loadRemote, locks })
export const saved = createSavedStore({ box: savedBox(storage ?? memory()), session, loadRemote, locks })

// The same site open in another tab: follow the phone's copy there.
if (typeof window !== 'undefined') {
  window.addEventListener('storage', (event) => {
    if (event.key === null || event.key === CART_KEY || event.key === LEGACY_LIST_KEY) cart.localChanged()
    if (event.key === null || event.key === SAVED_KEY) saved.localChanged()
  })
}

/* ---------------- watching them ---------------- */

export const useCart = () => useSyncExternalStore(cart.subscribe, cart.getState, cart.getState)

// These answer a yes or no, so the fifty-odd cards on the home page only redraw
// when their own answer changes, not every time anything is added.
export const useInCart = (slug, variantId = null) =>
  useSyncExternalStore(cart.subscribe, () => hasLine(cart.getState().items, slug, variantId))

export const useCartFull = () => useSyncExternalStore(cart.subscribe, () => cart.getState().items.length >= MAX_ITEMS)

export const useSaved = () => useSyncExternalStore(saved.subscribe, saved.getState, saved.getState)

export const useIsSaved = (slug) => useSyncExternalStore(saved.subscribe, () => saved.isSaved(slug))

export const useSavedCount = () => useSyncExternalStore(saved.subscribe, () => saved.getState().items.length)
