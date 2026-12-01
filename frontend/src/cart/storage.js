/**
 * What a guest's cart and saved plants look like on the phone, and reading them
 * back safely.
 *
 * Each is one localStorage entry holding a version and the data:
 *
 *   stomatalworld.cart    {"v":1,"lines":[{slug, variant_id, size, qty, name, ...}]}
 *   stomatalworld.saved   {"v":1,"slugs":["peace-lily", ...]}   newest first
 *
 * The version lets a later shop change the shape and still read an old phone.
 * Before the cart there was My list, a bare array under `stomatalworld.list`;
 * it is read once, written back in the new shape, and removed, so nobody loses
 * a list they made.
 *
 * Storage can be missing, full, switched off or edited by hand. Every read and
 * write is wrapped: the worst case is a cart that lasts for this visit only.
 */
import { MAX_ITEMS, parseLines, storedLine } from './lines.js'

export const CART_KEY = 'stomatalworld.cart'
export const LEGACY_LIST_KEY = 'stomatalworld.list'
export const SAVED_KEY = 'stomatalworld.saved'
export const VERSION = 1

/** The most plants a guest can save on a phone. Keep in step with MAX_WISHLIST in app/services/wishlist.py. */
export const MAX_SAVED = 100

const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/

const readJson = (text) => {
  if (typeof text !== 'string') return undefined
  try {
    return JSON.parse(text)
  } catch {
    return undefined
  }
}

/* ---------------- the cart ---------------- */

/**
 * A stored cart, read back: the current shape, or My list's bare array. A
 * version this shop does not know yet is read for its lines if it has any,
 * which is the best an older tab open beside a newer one can do.
 */
export function parseCart(text) {
  const data = readJson(text)
  if (Array.isArray(data)) return parseLines(data)
  if (data && typeof data === 'object') return parseLines(data.lines)
  return []
}

export const serialiseCart = (lines) =>
  JSON.stringify({ v: VERSION, lines: lines.slice(0, MAX_ITEMS).map(storedLine) })

/* ---------------- saved plants ---------------- */

/** A stored list of saved plants, read back: valid addresses only, each once, newest first. */
export function parseSaved(text) {
  const data = readJson(text)
  const slugs = Array.isArray(data?.slugs) ? data.slugs : []
  const seen = new Set()
  for (const slug of slugs) {
    if (typeof slug !== 'string' || slug.length > 160 || !SLUG.test(slug) || seen.has(slug)) continue
    seen.add(slug)
    if (seen.size === MAX_SAVED) break
  }
  return [...seen]
}

export const serialiseSaved = (slugs) => JSON.stringify({ v: VERSION, slugs: slugs.slice(0, MAX_SAVED) })

/* ---------------- one entry ---------------- */

/**
 * One entry in the phone's storage: `read()` gives the data (never throws),
 * `write(data)` saves it (an empty list removes the entry) and says whether it could.
 *
 * `legacyKey`, if given, is an older entry read when the current one is
 * missing: it is moved across in the current shape and removed.
 */
export function createBox({ key, parse, serialise, legacyKey = null, storage = globalThis.localStorage }) {
  function write(data) {
    try {
      if (data.length === 0) storage.removeItem(key)
      else storage.setItem(key, serialise(data))
      return true
    } catch {
      // Full or switched off: it just won't be there after a reload.
      return false
    }
  }

  function read() {
    let text = null
    try {
      text = storage.getItem(key)
    } catch {
      return []
    }
    if (text !== null || !legacyKey) return parse(text)

    let legacy = null
    try {
      legacy = storage.getItem(legacyKey)
    } catch {
      return []
    }
    const data = parse(legacy)
    // The old entry goes only once the new one holds what it had.
    if (legacy !== null && (data.length === 0 || write(data))) {
      try {
        storage.removeItem(legacyKey)
      } catch {
        /* read again next time: harmless */
      }
    }
    return data
  }

  return { key, legacyKey, read, write }
}

export const cartBox = (storage) =>
  createBox({ key: CART_KEY, legacyKey: LEGACY_LIST_KEY, parse: parseCart, serialise: serialiseCart, storage })

export const savedBox = (storage) =>
  createBox({ key: SAVED_KEY, parse: parseSaved, serialise: serialiseSaved, storage })
