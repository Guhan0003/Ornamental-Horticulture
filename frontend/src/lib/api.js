/**
 * Client for the FastAPI backend.
 *
 * Production builds talk to the Mumbai API and development builds to a
 * local one. Set VITE_API_URL (frontend/.env.local, or the Amplify
 * environment variables) to point somewhere else.
 */

import { invoiceName, saveResponse } from './download.js'

const PRODUCTION_API = 'https://api.stomatalworld.app'
const DEVELOPMENT_API = 'http://localhost:8000'

// Vite replaces import.meta.env when it builds; under `node --test` there is
// none, so the account client (which imports this) can still be tested.
const env = import.meta.env ?? {}

export const BASE_URL = (
  env.VITE_API_URL || (env.PROD ? PRODUCTION_API : DEVELOPMENT_API)
).replace(/\/$/, '')

const TOKEN_KEY = 'stomatalworld.token'

export const getToken = () => {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export const setToken = (token) => {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
  } catch {
    /* private mode — the session just won't survive a reload */
  }
}

export class ApiError extends Error {
  constructor(status, message) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

/**
 * Ask for a new access token with the refresh cookie, and keep it.
 *
 * One attempt at a time: a dashboard screen fires several requests together, and
 * when the token has run out they would all rotate the same cookie, and every one
 * after the first would be turned away. They share one refresh instead. Resolves
 * to whether a new token was kept.
 */
let refreshing = null

function refreshSession() {
  refreshing ??= fetch(`${BASE_URL}/api/v1/auth/refresh`, { method: 'POST', credentials: 'include' })
    .then(async (response) => {
      if (!response.ok) return false
      const { access_token } = await response.json()
      setToken(access_token)
      return true
    })
    .catch(() => false)
    .finally(() => {
      refreshing = null
    })
  return refreshing
}

async function request(path, { auth = false, raw, file = false, retried = false, ...options } = {}) {
  const headers = { ...options.headers }

  // A content type says what a request is sending, so only a request that sends
  // something gets one. On a plain read it is not just pointless: the API is a
  // different address from the page, and a browser will not send a cross-site
  // request with that header until it has first asked the server's permission in
  // a separate round trip. That cost about a quarter of a second before the plant
  // list or any plant's page could start loading.
  if (!raw && options.body !== undefined) headers['Content-Type'] = 'application/json'

  if (auth) {
    const token = getToken()
    if (token) headers.Authorization = `Bearer ${token}`
  }

  let response
  try {
    response = await fetch(`${BASE_URL}/api/v1${path}`, { ...options, headers })
  } catch {
    throw new ApiError(0, 'Could not reach the server. Check your connection and try again.')
  }

  // The access token is short on purpose. When it has run out, the refresh cookie
  // gets a new one and the request is sent again, once, so the owner is only
  // shown the sign-in screen when the session itself is over.
  if (response.status === 401 && auth && !retried && (await refreshSession())) {
    return request(path, { auth, raw, file, retried: true, ...options })
  }

  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`
    try {
      const body = await response.json()
      if (typeof body.detail === 'string') detail = body.detail
      else if (typeof body.detail?.message === 'string') detail = body.detail.message
      // FastAPI validation errors arrive as a list of field problems
      else if (Array.isArray(body.detail)) {
        detail = body.detail
          .map((e) => `${(e.loc ?? []).filter((part) => part !== 'body').join(' › ')}: ${e.msg}`)
          .join('\n')
      }
    } catch {
      /* keep the status-line fallback */
    }
    throw new ApiError(response.status, detail)
  }

  // A file (an invoice): the response itself, to be saved.
  if (file) return response
  return response.status === 204 ? null : response.json()
}

const body = (data) => JSON.stringify(data)

/**
 * Where to load an image from. Supabase URLs are already absolute; local
 * development stores paths like /media/x.webp on the API server. The stored
 * value is left untouched, so saving never bakes localhost into the database.
 */
export const imageSrc = (url) => (!url || /^https?:\/\//.test(url) ? url : `${BASE_URL}${url}`)

/* ---------------- the baked catalogue ---------------- */

/**
 * Where the shop reads its plants from: files that ship with the site, written
 * at build time by scripts/build-catalogue.js.
 *
 * These come off the CDN next to whoever is asking, with no server and no
 * database in the way — so a QR scan never waits for the API in Sydney to wake
 * up, and never shows a price that was changed an hour ago. The only way they
 * change is a new build, and every save in the dashboard asks for one.
 *
 * Each file is the same JSON the matching API address returned, so everything
 * downstream of here is unchanged.
 */
const CATALOGUE = '/catalogue'

async function baked(path) {
  const response = await fetch(`${CATALOGUE}${path}`, { headers: { accept: 'application/json' } })
  if (!response.ok) throw new ApiError(response.status, `${path} is not in the catalogue`)
  return response.json()
}

/**
 * Read the baked file; if it is not there, ask the API instead.
 *
 * Two cases need that. In development nothing is baked at all, so the shop runs
 * against a live API as it always did. And in production a file that is somehow
 * missing degrades to the slower, older path rather than to a broken page — the
 * API stays the authority, so a plant that genuinely does not exist still comes
 * back as a 404 from it.
 */
const bakedOr = (path, ask) => baked(path).catch(() => request(ask))

/* ---------------- public ---------------- */

/**
 * Plants already fetched this visit, so tapping a suggestion shows the page
 * at once instead of spending another round trip on a bad connection.
 * Cleared on reload, which is as long as anyone's shop visit lasts.
 */
const visited = new Map()

/**
 * One plant, with everything its page needs.
 *
 * Read from the plant's own baked file, so a QR scan opens on a single small
 * file off the nearest CDN. The dashboard's editor passes `fresh` to go to the
 * API instead, because it must work on what was last saved rather than on what
 * the last build baked.
 */
export function getPlant(slug, { fresh = false } = {}) {
  if (!fresh) {
    const cached = visited.get(slug)
    if (cached) return Promise.resolve(cached)
  }

  const name = encodeURIComponent(slug)
  const load = fresh
    ? request(`/plants/${name}?fresh=1`)
    : bakedOr(`/plants/${name}.json`, `/plants/${name}`)

  return load.then((plant) => {
    visited.set(slug, plant)
    return plant
  })
}

/**
 * Warm the cache for a plant we expect to be opened next, quietly.
 *
 * Skipped when the phone says the connection is slow or the visitor asked to
 * save data: on those exact connections an extra request is the problem, not
 * the fix. Failures are ignored — this is an optimisation, not a feature.
 */
export function prefetchPlant(slug) {
  if (visited.has(slug)) return

  const link = navigator.connection
  if (link?.saveData || /2g/.test(link?.effectiveType ?? '')) return

  // Fetching a plant is not counted as a view (a page counts itself when it is
  // shown, see recordView), so nothing needs marking.
  const name = encodeURIComponent(slug)
  bakedOr(`/plants/${name}.json`, `/plants/${name}`)
    .then((plant) => visited.set(slug, plant))
    .catch(() => {})
}

/** A plant's page changed, so what we remembered about it is stale. */
export const forgetPlant = (slug) => visited.delete(slug)

/**
 * Tell the server something happened, without waiting for an answer.
 *
 * A beacon is finished by the browser in the background, even if the page is left
 * in the same moment, and it cannot slow anything down or show anyone an error.
 */
function beacon(path) {
  const url = `${BASE_URL}/api/v1${path}`
  try {
    if (navigator.sendBeacon?.(url)) return
    fetch(url, { method: 'POST', keepalive: true }).catch(() => {})
  } catch {
    /* counting is never worth a broken page */
  }
}

/** Count one press of a plant's WhatsApp order button. */
export const recordTap = (slug) => beacon(`/plants/${encodeURIComponent(slug)}/tap`)

/**
 * Count a whole "My list" as sent: one tap for each plant in it.
 *
 * One request, not one per plant. Sending a ten-plant list used to fire ten
 * beacons in the same moment the customer left for WhatsApp, which is the worst
 * moment to be waking the server ten times over. The plants go in the address in
 * the same shape as the order link, because a beacon with a body has to declare
 * a content type and that costs a permission round trip.
 */
export function recordTaps(slugs) {
  const wanted = slugs.filter(Boolean)
  if (wanted.length === 0) return
  beacon(`/plants/taps?p=${wanted.map(encodeURIComponent).join(',')}`)
}

// Plants already counted during this page's life, so shuffling back and forth
// between pages in one visit is one scan, as it was when scans were counted by
// fetching the data (which a visit did once per plant).
const counted = new Set()

/**
 * Count a plant's page as shown to someone: this is a scan.
 *
 * Called once the page is on screen. It used to be counted by the request that
 * fetched the plant's data, but that data is now kept at the CDN for speed, and a
 * request the CDN answers never reaches the server to be counted.
 */
export function recordView(slug) {
  if (counted.has(slug)) return
  counted.add(slug)
  beacon(`/plants/${encodeURIComponent(slug)}/view`)
}

/**
 * Every plant, A–Z, as small summaries.
 *
 * The baked index, so the shop opens without waiting on a server. The dashboard
 * passes `fresh` to go to the API, so what has just been saved is never hidden
 * behind what the last build baked.
 */
export const listPlants = ({ fresh = false } = {}) =>
  fresh ? request('/plants?fresh=1') : bakedOr('/index.json', '/plants')

/**
 * The contact details the owner has saved in the dashboard. Public, because every
 * page builds its call and WhatsApp buttons from them. Anything never saved is left
 * out, and the site keeps the details built into it for those.
 *
 * Baked with the catalogue; the dashboard passes `fresh` so it shows what was
 * last saved.
 */
export const getSettings = ({ fresh = false } = {}) =>
  fresh ? request('/settings?fresh=1') : bakedOr('/settings.json', '/settings')

/* ---------------- auth ---------------- */

export async function login(email, password) {
  // OAuth2 password flow expects form encoding, not JSON.
  const form = new URLSearchParams({ username: email, password })
  let response
  try {
    response = await fetch(`${BASE_URL}/api/v1/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: form,
      // The reply sets the refresh cookie, which the API is a different address
      // from the page and so only keeps when asked to.
      credentials: 'include',
    })
  } catch {
    throw new ApiError(0, 'Could not reach the server. Check your connection and try again.')
  }

  if (!response.ok) {
    if (response.status === 401) throw new ApiError(401, 'Incorrect email or password')

    // The lockout after repeated wrong guesses says how long to wait, which
    // is the one thing worth repeating back; anything else gets a plain line.
    let detail = 'Could not sign in'
    if (response.status === 429) {
      try {
        const body = await response.json()
        if (typeof body.detail === 'string') detail = body.detail
      } catch {
        detail = 'Too many failed sign-in attempts. Try again later.'
      }
    }
    throw new ApiError(response.status, detail)
  }

  const { access_token } = await response.json()
  setToken(access_token)
  return access_token
}

/**
 * Sign out: revoke this browser's session on the server, then forget the token.
 * The token is dropped even if the server cannot be reached, so the screen never
 * stays signed in; the session then simply runs to its end.
 */
export function logout() {
  setToken(null)
  return fetch(`${BASE_URL}/api/v1/auth/logout`, { method: 'POST', credentials: 'include' }).catch(() => {})
}

/** Sign out of every browser the owner is signed in on, this one included. */
export async function logoutEverywhere() {
  try {
    await request('/auth/logout-all', { method: 'POST', auth: true })
  } finally {
    setToken(null)
  }
}

export const getMe = () => request('/auth/me', { auth: true })

/* ---------------- admin ---------------- */

export const createPlant = (data) =>
  request('/plants', { method: 'POST', body: body(data), auth: true })

export function updatePlant(slug, data) {
  // What we remembered about this plant is now out of date.
  forgetPlant(slug)
  return request(`/plants/${encodeURIComponent(slug)}`, {
    method: 'PATCH',
    body: body(data),
    auth: true,
  })
}

export function deletePlant(slug) {
  forgetPlant(slug)
  return request(`/plants/${encodeURIComponent(slug)}`, { method: 'DELETE', auth: true })
}

/** A plant's pot sizes as last saved, for the dashboard's plant form. */
export const getPlantSizes = (slug) => request(`/plants/${encodeURIComponent(slug)}/variants?fresh=1`)

/** Replace a plant's pot sizes with `data.variants`, in order; returns them as saved. */
export function savePlantSizes(slug, data) {
  forgetPlant(slug)
  return request(`/plants/${encodeURIComponent(slug)}/variants`, {
    method: 'PUT',
    body: body(data),
    auth: true,
  })
}

/** Save the contact details. All five are sent every time; returns what was saved. */
export const saveSettings = (data) =>
  request('/settings', { method: 'PUT', body: body(data), auth: true })

/** How often each plant has been looked at. Admin only. */
export const listViewCounts = (days = 30) => request(`/views?days=${days}`, { auth: true })

/**
 * Which payment provider the shop is using, if checkout is on at all.
 * No keys. A failure leaves the cart on WhatsApp.
 */
export const getPaymentConfig = () => request('/payments/config')

/** Payments the shop has taken. Admin only, and only a list. */
export const listPayments = () => request('/admin/payments', { auth: true })

/** After-payment follow-ups that gave up (the "Order received" email, ...). Admin only. */
export const listFailedPaymentTasks = () => request('/admin/payments/tasks?status=failed', { auth: true })

/** Start a failed follow-up over; it runs straight away. */
export const retryPaymentTask = (id) =>
  request(`/admin/payments/tasks/${id}/retry`, { method: 'POST', auth: true })

/* ---------------- the shop's orders ---------------- */

const orderPath = (publicId) => `/orders/${encodeURIComponent(publicId)}`

/**
 * The shop's orders, newest first: { items, next_cursor }. `params` may hold
 * status, q, day (an India date, YYYY-MM-DD), unseen, board, cursor and limit;
 * empty ones are left out.
 */
export function listOrders(params = {}) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '' && value !== false) query.set(key, String(value))
  }
  const text = query.toString()
  return request(`/orders${text ? `?${text}` : ''}`, { auth: true })
}

/** How many in each status, how many unseen, how many started today and not paid. */
export const getOrderSummary = () => request('/orders/summary', { auth: true })

/** Earlier India days with orders: [{ day, count }], newest first. */
export function listOrderDays({ before, limit } = {}) {
  const query = new URLSearchParams()
  if (before) query.set('before', before)
  if (limit) query.set('limit', String(limit))
  const text = query.toString()
  return request(`/orders/days${text ? `?${text}` : ''}`, { auth: true })
}

/** Every plant still to pack: { items, total_plants, total_orders }. */
export const getPickList = () => request('/orders/picklist', { auth: true })

/** One order, everything about it. */
export const getOrder = (publicId) => request(orderPath(publicId), { auth: true })

/** Move an order on, or cancel it (`to: 'cancelled'` with a reason). Returns it. */
export const changeOrderStatus = (publicId, to, { note = '', reason = '', fromStatus = null } = {}) =>
  request(`${orderPath(publicId)}/status`, {
    method: 'POST',
    // from_status: where the screen showed it. Moved since, and nothing is done (409 order_moved).
    body: body({ to, note, reason, ...(fromStatus ? { from_status: fromStatus } : {}) }),
    auth: true,
  })

/**
 * Several orders, each one step forward: moves are [{ public_id, from_status, to }].
 * Returns { moved: [public_id], refused: [{ public_id, number, message }] }.
 */
export const bulkOrderStatus = (moves) =>
  request('/orders/bulk-status', { method: 'POST', body: body({ moves }), auth: true })

/** Download an order's invoice (a PDF) and save it. Returns the file's name. */
export async function downloadOrderInvoice(publicId, number = '') {
  const response = await request(`${orderPath(publicId)}/invoice`, { auth: true, file: true })
  return saveResponse(response, invoiceName(number))
}

/** The shop collected the money itself. Returns the order. */
export const markOrderPaid = (publicId, note = '') =>
  request(`${orderPath(publicId)}/payment`, { method: 'POST', body: body({ status: 'paid', note }), auth: true })

/**
 * Write down a refund the shop has already made in PayU (or by UPI).
 *
 * Nothing here moves money: this records that it moved, which is what stops the
 * order showing "Refund due". `reference` is PayU's refund id or the bank's UTR,
 * and `amountMinor` is paise. Returns the order.
 */
export const recordOrderRefund = (publicId, { amountMinor, reference, note = '' }) =>
  request(`${orderPath(publicId)}/refund`, {
    method: 'POST',
    body: body({ amount_minor: amountMinor, reference, note }),
    auth: true,
  })

/* ---------------- reviews ---------------- */

/** Reviews, newest first: { items, next_cursor }. `status`: pending, published or hidden. */
export function listReviews({ status, cursor } = {}) {
  const query = new URLSearchParams()
  if (status) query.set('status', status)
  if (cursor) query.set('cursor', cursor)
  return request(`/reviews?${query}`, { auth: true })
}

/** How many wait to be read, are published, and are hidden. */
export const getReviewSummary = () => request('/reviews/summary', { auth: true })

/**
 * Publish a review or hide it (`to`: 'published' or 'hidden'). `revision` is the one
 * on screen: if the customer has changed it since, nothing is done (409). Returns it.
 */
export const decideReview = (id, to, revision) =>
  request(`/reviews/${encodeURIComponent(id)}/decision`, {
    method: 'POST',
    body: body({ to, revision }),
    auth: true,
  })

/** Upload a photo; returns { url, placeholder, background, width, height, size_bytes }. */
export function uploadImage(file) {
  const form = new FormData()
  form.append('file', file)
  return request('/media', { method: 'POST', body: form, raw: true, auth: true })
}
