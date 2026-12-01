/**
 * The pot sizes a plant is sold in, as the dashboard's plant form edits them.
 * Keep in step with backend/app/services/variants.py and schemas/variant.py.
 *
 * The rule the form is built on: the default size's price IS the plant's price.
 * The backend keeps the two equal both ways, so the form holds them once. The
 * price fields at the top of "Price & availability" stay where the price is
 * edited, and the default size in the list only owns what the plant has no
 * field for: its name, SKU and stock count. The other sizes own everything.
 *
 * So a plant sold in one size is edited exactly as it was before sizes existed,
 * and its sizes are only ever sent when something here changed.
 */
import { AVAILABILITY, MAX_PRICE, formatPrice, toMinor, toRupees } from '../lib/commerce.js'

// The backend's limits (schemas/variant.py and the PlantVariant columns).
export const MAX_SIZES = 10
export const MAX_STOCK = 100_000
export const LABEL_MAX = 80
export const SKU_MAX = 64
export const NOTE_MAX = 120

/** The fields a default size takes from the plant (services/variants.py MIRRORED). */
export const PLANT_PRICE_FIELDS = ['price', 'original_price', 'price_note', 'availability']

let made = 0
const newKey = () => `new-${++made}`

const blankPrices = () => ({ price: '', original_price: '', price_note: '', availability: 'in_stock' })

/** A size the owner is adding: nothing filled in, not saved, not the default. */
export const blankSize = () => ({
  key: newKey(),
  id: null,
  label: '',
  sku: '',
  stock: '',
  ...blankPrices(),
  is_default: false,
})

/** The sizes as GET/PUT /plants/{slug}/variants returns them, as the form edits them. */
export function sizesFromApi(variants) {
  return variants.map((variant) => ({
    key: `id-${variant.id}`,
    id: variant.id,
    label: variant.label ?? '',
    sku: variant.sku ?? '',
    stock: variant.stock_quantity == null ? '' : String(variant.stock_quantity),
    price: toRupees(variant.price_minor),
    original_price: toRupees(variant.original_price_minor),
    price_note: variant.price_note ?? '',
    availability: variant.availability ?? 'in_stock',
    is_default: Boolean(variant.is_default),
  }))
}

/** The default size's prices from an API answer, as the plant form's own fields. */
export function plantPricesFromApi(variants) {
  const chosen = variants.find((variant) => variant.is_default)
  if (!chosen) return {}
  return {
    price: toRupees(chosen.price_minor),
    original_price: toRupees(chosen.original_price_minor),
    price_note: chosen.price_note ?? '',
    availability: chosen.availability ?? 'in_stock',
  }
}

export const defaultOf = (sizes) => sizes.find((size) => size.is_default) ?? null

/**
 * What the list says about itself, for telling whether anything changed. The
 * default's prices are left out: they are the plant's, and a change to them is
 * a change to the plant, which the plant save carries.
 */
export function sizesSignature(sizes) {
  if (!sizes) return ''
  return JSON.stringify(
    sizes.map(({ key, ...size }) => {
      if (!size.is_default) return size
      const own = { ...size }
      for (const field of PLANT_PRICE_FIELDS) delete own[field]
      return own
    }),
  )
}

/* ---------------- editing the list ---------------- */

export function updateSize(sizes, key, patch) {
  return sizes.map((size) => (size.key === key ? { ...size, ...patch } : size))
}

export function addSize(sizes) {
  if (sizes.length >= MAX_SIZES) return sizes
  return [...sizes, blankSize()]
}

/** The default cannot be removed: another size has to become the default first. */
export function removeSize(sizes, key) {
  const size = sizes.find((s) => s.key === key)
  if (!size || size.is_default) return sizes
  return sizes.filter((s) => s.key !== key)
}

export function moveSize(sizes, key, direction) {
  const from = sizes.findIndex((size) => size.key === key)
  const to = from + direction
  if (from < 0 || to < 0 || to >= sizes.length) return sizes
  const next = [...sizes]
  ;[next[from], next[to]] = [next[to], next[from]]
  return next
}

/**
 * Make another size the default. Its prices become the plant's (the backend
 * copies the default onto the plant when the sizes are saved), and the old
 * default takes the plant's current prices with it, so nothing typed is lost.
 *
 * Returns the new list and the patch for the plant's own price fields.
 */
export function makeDefault(sizes, key, plant) {
  const chosen = sizes.find((size) => size.key === key)
  if (!chosen || chosen.is_default) return { sizes, plantPatch: {} }

  const plantPatch = pick(chosen, PLANT_PRICE_FIELDS)
  const fromPlant = pick(plant, PLANT_PRICE_FIELDS)
  const next = sizes.map((size) => {
    if (size.key === key) return { ...size, ...blankPrices(), is_default: true }
    if (size.is_default) return { ...size, ...fromPlant, is_default: false }
    return size
  })
  return { sizes: next, plantPatch }
}

const pick = (source, fields) => Object.fromEntries(fields.map((field) => [field, source[field]]))

/** The sizes with the default's prices filled in from the plant, as they will be saved. */
export const withPlantPrices = (sizes, plant) =>
  sizes.map((size) => (size.is_default ? { ...size, ...pick(plant, PLANT_PRICE_FIELDS) } : size))

/* ---------------- checking ---------------- */

export function moneyProblem(minor) {
  if (Number.isNaN(minor)) return 'Use numbers only, like 399 or 399.50.'
  if (minor !== null && (minor < 1 || minor > MAX_PRICE * 100)) {
    return `Use an amount between ₹1 and ₹${MAX_PRICE.toLocaleString('en-IN')}.`
  }
  return null
}

/** "" is "not counted"; otherwise a whole number the backend accepts, or NaN. */
export function toStock(text) {
  const cleaned = String(text).replace(/[,\s]/g, '')
  if (!cleaned) return null
  if (!/^\d+$/.test(cleaned)) return NaN
  return Number(cleaned)
}

const casefold = (text) => text.trim().toLocaleLowerCase('en')

/**
 * What the backend would refuse, said next to the field it is about. Keys are
 * `${size.key}.${field}`; `sizes` is for the list as a whole. The default's
 * prices are the plant's and are checked with the plant's own fields.
 */
export function validateSizes(sizes) {
  const errors = {}
  if (sizes.length > MAX_SIZES) errors.sizes = `A plant can be sold in at most ${MAX_SIZES} sizes.`
  if (sizes.filter((size) => size.is_default).length !== 1) {
    errors.sizes = 'Choose exactly one size as the default.'
  }

  const several = sizes.length > 1
  const labels = new Map()
  const skus = new Map()
  for (const size of sizes) {
    const label = size.label.trim()
    if (several && !label) errors[`${size.key}.label`] = 'Give each size a name, such as “6-inch pot”.'
    else if (label.length > LABEL_MAX) errors[`${size.key}.label`] = `Keep it under ${LABEL_MAX} characters.`
    if (label) labels.set(casefold(label), [...(labels.get(casefold(label)) ?? []), size.key])

    const sku = size.sku.trim()
    if (sku.length > SKU_MAX) errors[`${size.key}.sku`] = `Keep it under ${SKU_MAX} characters.`
    if (sku) skus.set(sku, [...(skus.get(sku) ?? []), size.key])

    const stock = toStock(size.stock)
    if (Number.isNaN(stock) || stock > MAX_STOCK) {
      errors[`${size.key}.stock`] = `A whole number from 0 to ${MAX_STOCK.toLocaleString('en-IN')}, or leave it empty.`
    }

    if (size.is_default) continue

    const price = toMinor(size.price)
    const original = toMinor(size.original_price)
    const priceProblem = moneyProblem(price)
    if (priceProblem) errors[`${size.key}.price`] = priceProblem
    const originalProblem = moneyProblem(original)
    if (originalProblem) errors[`${size.key}.original_price`] = originalProblem
    else if (original !== null && price === null) errors[`${size.key}.original_price`] = 'Add the price first.'
    else if (original !== null && !Number.isNaN(price) && original <= price) {
      errors[`${size.key}.original_price`] = 'Must be higher than the price.'
    }
    if (size.price_note.trim().length > NOTE_MAX) {
      errors[`${size.key}.price_note`] = `Keep it under ${NOTE_MAX} characters.`
    }
    if (!AVAILABILITY.some((option) => option.value === size.availability)) {
      errors[`${size.key}.availability`] = 'Choose one.'
    }
  }

  for (const keys of labels.values()) {
    if (keys.length > 1) for (const key of keys) errors[`${key}.label`] = 'Two sizes have this name.'
  }
  for (const keys of skus.values()) {
    if (keys.length > 1) for (const key of keys) errors[`${key}.sku`] = 'Two sizes have this SKU.'
  }
  return errors
}

/* ---------------- saving ---------------- */

/** The body for PUT /plants/{slug}/variants: every size, in order, the default's prices from the plant. */
export function toSizesPayload(sizes, plant) {
  return {
    variants: withPlantPrices(sizes, plant).map((size) => {
      const stock = toStock(size.stock)
      return {
        ...(size.id != null ? { id: size.id } : {}),
        label: size.label.trim(),
        sku: size.sku.trim() || null,
        price_minor: toMinor(size.price),
        original_price_minor: toMinor(size.original_price),
        price_note: size.price_note.trim(),
        availability: size.availability,
        stock_quantity: stock,
        is_default: size.is_default,
      }
    }),
  }
}

const API_FIELDS = {
  label: 'label',
  sku: 'sku',
  price_minor: 'price',
  original_price_minor: 'original_price',
  price_note: 'price_note',
  availability: 'availability',
  stock_quantity: 'stock',
}

/**
 * The server's refusal, put next to the field it is about where that can be
 * told, and on the list as a whole otherwise. `message` is an ApiError's: a
 * sentence from services/variants.py, or FastAPI's field problems flattened by
 * lib/api.js into "variants › 1 › price_minor: …" lines.
 */
export function serverSizeErrors(message, sizes) {
  const errors = {}
  const general = []
  const text = String(message ?? '')

  const fieldLine = /^variants › (\d+)(?: › (\w+))?: (.*)$/
  const lines = text.split('\n').filter(Boolean)
  if (lines.length && lines.every((line) => fieldLine.test(line))) {
    for (const line of lines) {
      const [, index, field, problem] = line.match(fieldLine)
      const size = sizes[Number(index)]
      const said = problem.replace(/^Value error, /, '')
      const where = !field ? (/original/i.test(said) ? 'original_price' : 'price') : API_FIELDS[field]
      if (size && where) errors[`${size.key}.${where}`] = said
      else general.push(said)
    }
  } else {
    const mark = (field, keys, said) => keys.forEach((key) => (errors[`${key}.${field}`] = said))
    const sameName = (a, b) => casefold(a) === casefold(b)
    const taken = text.match(/The SKU (.+) is already used/)
    if (taken) {
      const hits = sizes.filter((size) => size.sku.trim() === taken[1]).map((s) => s.key)
      if (hits.length) mark('sku', hits, text)
      else general.push(text)
    } else if (/same SKU/.test(text)) {
      const hits = sizes.filter(
        (size) => size.sku.trim() && sizes.some((o) => o !== size && o.sku.trim() === size.sku.trim()),
      )
      if (hits.length) mark('sku', hits.map((s) => s.key), text)
      else general.push(text)
    } else if (/same name/.test(text)) {
      const hits = sizes.filter(
        (size) => size.label.trim() && sizes.some((o) => o !== size && sameName(o.label, size.label)),
      )
      if (hits.length) mark('label', hits.map((s) => s.key), text)
      else general.push(text)
    } else if (/Give each size a name/.test(text)) {
      const hits = sizes.filter((size) => !size.label.trim()).map((s) => s.key)
      if (hits.length) mark('label', hits, text)
      else general.push(text)
    } else if (text) {
      general.push(text)
    }
  }

  if (general.length) errors.sizes = general.join('\n')
  return errors
}

/* ---------------- saying it ---------------- */

/** "₹399 (was ₹499) · In stock · with pot", for a size shown without its inputs. */
export function priceSummary(size) {
  const price = toMinor(size.price)
  const original = toMinor(size.original_price)
  const parts = []
  if (price == null || Number.isNaN(price)) parts.push('Price on request')
  else parts.push(original > price ? `${formatPrice(price)} (was ${formatPrice(original)})` : formatPrice(price))
  parts.push(AVAILABILITY.find((option) => option.value === size.availability)?.label ?? '')
  if (size.price_note.trim()) parts.push(size.price_note.trim())
  return parts.filter(Boolean).join(' · ')
}

/** What a single size has beyond its price: "6-inch pot · SKU PL-6 · 4 counted". */
export function ownDetails(size) {
  const parts = []
  if (size.label.trim()) parts.push(size.label.trim())
  if (size.sku.trim()) parts.push(`SKU ${size.sku.trim()}`)
  const stock = toStock(size.stock)
  if (stock === 0) parts.push('none left')
  else if (stock != null && !Number.isNaN(stock)) parts.push(`${stock} in stock`)
  return parts.join(' · ')
}
