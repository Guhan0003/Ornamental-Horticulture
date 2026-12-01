/**
 * The sizes a plant is sold in, read live from the public endpoint
 * GET /api/v1/plants/{slug}/variants.
 *
 * Not from the baked catalogue, which carries only the plant's own (default)
 * price: a size added on the dashboard does not rebuild the shop, so the
 * catalogue cannot say whether there is a choice. The endpoint is kept at the
 * CDN for a minute, so this costs one small request per plant page, and the
 * answer is remembered for the rest of the visit.
 *
 * Never sends a content type, so the browser does not first ask the API's
 * permission in a separate round trip (see request() in lib/api.js).
 */
import { BASE_URL } from '../lib/api.js'

const known = new Map()

/** The plant's sizes in the shop's order, or [] when they cannot be read. */
export function readSizes(slug) {
  if (!known.has(slug)) {
    const reading = fetch(`${BASE_URL}/api/v1/plants/${encodeURIComponent(slug)}/variants`)
      .then((response) => (response.ok ? response.json() : []))
      .then((sizes) => (Array.isArray(sizes) ? sizes : []))
      .catch(() => [])
      .then((sizes) => {
        // A failed read is tried again next time rather than remembered.
        if (sizes.length === 0) known.delete(slug)
        return sizes
      })
    known.set(slug, reading)
  }
  return known.get(slug)
}

/** Whether a plant's sizes give the shopper a choice: two or more. */
export const hasChoice = (sizes) => Array.isArray(sizes) && sizes.length > 1

/** The size a shopper starts on: the shop's default, else the first. */
export const defaultSize = (sizes) => sizes.find((size) => size.is_default) ?? sizes[0] ?? null
