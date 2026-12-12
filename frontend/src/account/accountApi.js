/**
 * Client for the customer routes, /api/v1/account/*.
 *
 * Kept apart from lib/api.js, which serves the shop and the dashboard, because
 * customers sign in differently:
 *
 * - a short access token sent as a bearer header, held in memory (session.js);
 * - a refresh cookie, HttpOnly, scoped by the server to /api/v1/account/auth, so
 *   only those requests carry `credentials: 'include'`;
 * - a 401 on any other request renews the access token once, then retries.
 *
 * Every function here returns the server's JSON or throws an ApiError whose
 * `message` is a sentence fit to show and whose `code` (when the server sent one,
 * like `terms_required`) is for the code to act on. `detail` is the server's own
 * detail when it was an object, so the extra fields some refusals carry (the
 * fresh preview with `price_changed`, the lines with `cart_problems`) can be read.
 */
import { invoiceName, saveResponse } from '../lib/download.js'
import { ApiError, BASE_URL } from '../lib/api.js'
import {
  getAccessToken,
  getState,
  hasSignedInHint,
  setSignedIn,
  setSignedOut,
  setUnreachable,
  updateUser,
} from './session.js'

const ACCOUNT = `${BASE_URL}/api/v1/account`
const UNREACHABLE = 'Could not reach the server. Check your connection and try again.'

/* ---------------- errors ---------------- */

/**
 * The server's `detail`, turned into one readable sentence and an optional code.
 * It is a string for most errors, `{code, message}` for the ones the shop must act
 * on, and a list of field problems for a validation error.
 */
export function readDetail(body, fallback) {
  const detail = body?.detail
  if (typeof detail === 'string') return { message: detail, code: null }
  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    return { message: detail.message || fallback, code: detail.code || null }
  }
  if (Array.isArray(detail) && detail.length) {
    // Pydantic's messages start "Value error, " for checks the API wrote itself,
    // which already read as sentences; the rest name the field they are about.
    const message = detail
      .map((item) => String(item?.msg ?? '').replace(/^Value error, /, ''))
      .filter(Boolean)
      .join(' ')
    return { message: message || fallback, code: null }
  }
  return { message: fallback, code: null }
}

async function toError(response) {
  let body = null
  try {
    body = await response.json()
  } catch {
    /* not JSON: keep the fallback */
  }
  const { message, code } = readDetail(body, `${response.status} ${response.statusText}`.trim())
  const error = new ApiError(response.status, message)
  error.code = code
  const detail = body?.detail
  error.detail = detail && typeof detail === 'object' && !Array.isArray(detail) ? detail : null
  error.retryAfter = Number(response.headers.get('retry-after')) || null
  return error
}

/* ---------------- the request ---------------- */

const isAuthPath = (path) => path.startsWith('/auth/')

async function send(path, { method = 'GET', body, token, raw = false } = {}) {
  const headers = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (token) headers.Authorization = `Bearer ${token}`

  let response
  try {
    response = await fetch(`${ACCOUNT}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      // Only the sign-in routes need the refresh cookie, and only they get it.
      credentials: isAuthPath(path) ? 'include' : 'omit',
    })
  } catch {
    throw new ApiError(0, UNREACHABLE)
  }
  if (!response.ok) throw await toError(response)
  if (raw) return response
  return response.status === 204 ? null : response.json()
}

/**
 * A request as the signed-in customer. A 401 means the access token has expired
 * (it lasts minutes): renew it once and try again. If renewing fails, the session
 * is over and the store says so.
 */
async function authed(path, options = {}) {
  const token = getAccessToken()
  if (!token) {
    setSignedOut()
    throw new ApiError(401, 'Please sign in again')
  }
  try {
    return await send(path, { ...options, token })
  } catch (error) {
    if (error.status !== 401) throw error
  }
  const renewed = await refreshSession()
  if (!renewed) throw new ApiError(401, 'Please sign in again')
  return send(path, { ...options, token: getAccessToken() })
}

/* ---------------- staying signed in ---------------- */

let refreshing = null

/** Wait, for tests to swap out. */
export const timing = { sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)) }

async function refreshOnce() {
  try {
    setSignedIn(await send('/auth/refresh', { method: 'POST' }))
    return true
  } catch (error) {
    if (error.status === 401 || error.status === 403) return false
    throw error
  }
}

async function doRefresh() {
  // The refresh token is rotated on every use, so two tabs renewing in the same
  // instant would leave one holding a dead token. A Web Lock makes the tabs take
  // turns where the browser has one; where it has not, a single retry a moment
  // later picks up the cookie the other tab was just given.
  const run = async () => (await refreshOnce()) || (await timing.sleep(400), refreshOnce())
  const locks = globalThis.navigator?.locks
  try {
    const ok = locks ? await locks.request('stomatalworld-refresh', run) : await run()
    if (!ok) setSignedOut()
    return ok
  } catch {
    // Offline or the server is down: not signed out, just not renewed this time.
    return false
  }
}

/**
 * Renew the access token from the refresh cookie. Concurrent callers share one
 * request. Resolves true if signed in afterwards.
 */
export function refreshSession() {
  refreshing ??= doRefresh().finally(() => {
    refreshing = null
  })
  return refreshing
}

/**
 * On page load: sign back in from the cookie, but only in a browser that had
 * someone signed in. Everyone else is signed out at once, without a request.
 */
export async function restoreSession() {
  if (!hasSignedInHint()) {
    setSignedOut()
    return false
  }
  const ok = await refreshSession()
  // Renewing can fail without an answer (offline): don't leave the page waiting
  // on a status that will never come.
  if (!ok && getState().status === 'unknown') setUnreachable()
  return ok
}

/* ---------------- signing in ---------------- */

/** "Continue with Google": `credential` is the ID token Google's button gives. */
export async function signInWithGoogle(credential, { acceptTerms = false } = {}) {
  const signedIn = await send('/auth/google', {
    method: 'POST',
    body: { credential, accept_terms: acceptTerms },
  })
  setSignedIn(signedIn)
  return signedIn
}

/**
 * Send a one-time code. `channel` is 'email' or 'phone'; `purpose` is 'sign_in',
 * 'sign_up' or 'reset_password'. Resolves `{sent, resend_after}`.
 *
 * For signing in and resetting, the server answers the same whether or not an
 * account holds that address, so the answer says nothing about who has one. For
 * signing up it refuses an address that is taken, with code `account_exists`.
 */
export const sendCode = (channel, destination, purpose = 'sign_in') =>
  send('/auth/otp/send', { method: 'POST', body: { channel, destination, purpose } })

/**
 * Make the account with one contact, the email or the mobile the customer chose,
 * proved by the sign-up code sent to it. Refusals carry a code the flow acts on:
 * `terms_required` (the code stays usable), `wrong_code` (not used up), or
 * `account_exists`.
 */
export async function signUp({ name, channel, destination, password, code, acceptTerms = false }) {
  const signedIn = await send('/auth/signup', {
    method: 'POST',
    body: { name, channel, destination, password, code, accept_terms: acceptTerms },
  })
  setSignedIn(signedIn)
  return signedIn
}

/** Sign in with an email or mobile number and the password. */
export async function signInWithPassword(identifier, password) {
  const signedIn = await send('/auth/login', { method: 'POST', body: { identifier, password } })
  setSignedIn(signedIn)
  return signedIn
}

/** Sign in to an existing account with a code. A code never makes an account. */
export async function verifySignInCode({ channel, destination, code }) {
  const signedIn = await send('/auth/otp/verify', { method: 'POST', body: { channel, destination, code } })
  setSignedIn(signedIn)
  return signedIn
}

/** A new password, proved by a reset code. Signs in afterwards; every other session ends. */
export async function resetPassword({ channel, destination, code, password }) {
  const signedIn = await send('/auth/password/reset', {
    method: 'POST',
    body: { channel, destination, code, password },
  })
  setSignedIn(signedIn)
  return signedIn
}

export async function signOut() {
  try {
    await send('/auth/logout', { method: 'POST' })
  } finally {
    setSignedOut()
  }
}

export async function signOutEverywhere() {
  try {
    await authed('/auth/logout-all', { method: 'POST' })
  } finally {
    setSignedOut()
  }
}

/* ---------------- adding or changing an email or phone ---------------- */

export const sendVerifyCode = (channel, destination) =>
  authed('/auth/verify/send', { method: 'POST', body: { channel, destination } })

export async function confirmVerifyCode(channel, destination, code) {
  const user = await authed('/auth/verify/confirm', {
    method: 'POST',
    body: { channel, destination, code },
  })
  updateUser(user)
  return user
}

/* ---------------- the profile ---------------- */

export const getProfile = () => authed('/me')

export async function updateProfile(fields) {
  const profile = await authed('/me', { method: 'PATCH', body: fields })
  updateUser({ name: profile.name })
  return profile
}

export const getConsents = () => authed('/me/consents')

export const acceptConsents = () => authed('/me/consents', { method: 'POST', body: { accept: true } })

/** Everything held about the customer, as `{blob, filename}` ready to save. */
export async function downloadMyData() {
  const response = await authed('/me/export', { raw: true })
  const disposition = response.headers.get('content-disposition') || ''
  const filename = /filename="?([^";]+)"?/i.exec(disposition)?.[1] || 'stomatalworld-my-data.json'
  return { blob: await response.blob(), filename }
}

export async function deleteAccount() {
  await authed('/me', { method: 'DELETE', body: { confirm: 'DELETE' } })
  setSignedOut()
}

/* ---------------- addresses ---------------- */

export const listAddresses = () => authed('/addresses')

export const createAddress = (address) => authed('/addresses', { method: 'POST', body: address })

export const updateAddress = (id, fields) =>
  authed(`/addresses/${encodeURIComponent(id)}`, { method: 'PATCH', body: fields })

export const deleteAddress = (id) =>
  authed(`/addresses/${encodeURIComponent(id)}`, { method: 'DELETE' })

export const makeDefaultAddress = (id) =>
  authed(`/addresses/${encodeURIComponent(id)}/default`, { method: 'POST' })

/** `{pincode, valid, likely_states, delivery}`; never throws for a bad pincode. */
export const lookupPincode = (pin) => authed(`/addresses/pincode/${encodeURIComponent(pin)}`)

/* ---------------- the cart and saved plants ---------------- */

// Used by the cart's store (frontend/src/cart/), which loads this file only
// once someone is signed in. Every cart answer is the whole cart at today's prices.

export const getCart = () => authed('/cart')

/** `items`: [{slug, variant_id (null: the default size), quantity}]. Adds; never send the same list twice. */
export const mergeCart = (items) => authed('/cart/merge', { method: 'POST', body: { items } })

export const setCartQuantity = (variantId, quantity) =>
  authed(`/cart/items/${encodeURIComponent(variantId)}`, { method: 'PUT', body: { quantity } })

export const removeFromCart = (variantId) =>
  authed(`/cart/items/${encodeURIComponent(variantId)}`, { method: 'DELETE' })

export const clearCart = () => authed('/cart', { method: 'DELETE' })

export const listSaved = () => authed('/wishlist')

/** `slugs`: newest first. Safe to repeat. Resolves `{items, skipped}`. */
export const mergeSaved = (slugs) => authed('/wishlist/merge', { method: 'POST', body: { slugs } })

export const savePlant = (slug) => authed(`/wishlist/${encodeURIComponent(slug)}`, { method: 'PUT' })

export const unsavePlant = (slug) => authed(`/wishlist/${encodeURIComponent(slug)}`, { method: 'DELETE' })

/* ---------------- checkout and orders ---------------- */

// The rules are the server's (app/services/orders/). A refusal keeps its code and
// its extra fields on `error.detail`: `preview` with price_changed, `lines` and
// `preview` with cart_problems, `missing` with not_ready_to_order.

const order = (publicId) => `/orders/${encodeURIComponent(publicId)}`

/**
 * What the review page shows. `addressId` null: the customer's default address.
 * `buyNow` ({slug, variant_id, quantity}, from a plant's Buy now) previews that one
 * plant instead of the cart.
 */
export const checkoutPreview = (addressId = null, buyNow = null) =>
  authed('/checkout/preview', {
    method: 'POST',
    body: { address_id: addressId, ...(buyNow ? { buy_now: buyNow } : {}) },
  })

/**
 * Place the order from the cart, or with `buyNow` the one plant it names (the cart
 * is then left as it is). `idempotencyKey` is one per checkout attempt: sent again
 * (a retry after a dropped connection) it returns the same order.
 */
export const placeOrder = ({ addressId, expectedTotal, idempotencyKey, note = '', buyNow = null }) =>
  authed('/orders', {
    method: 'POST',
    body: {
      address_id: addressId,
      expected_total_minor: expectedTotal,
      idempotency_key: idempotencyKey,
      note,
      ...(buyNow ? { buy_now: buyNow } : {}),
    },
  })

/** `{items, next_cursor}`, newest first. Pass `next_cursor` back for more. */
export const listOrders = (cursor = null) => authed(cursor ? `/orders?cursor=${encodeURIComponent(cursor)}` : '/orders')

export const getOrder = (publicId) => authed(order(publicId))

/**
 * Open a payment: `{mode, payment_id, amount_minor, currency}`, plus PayU's
 * `action` and signed `fields` for the browser to post there (orders/payu.js).
 */
export const startPayment = (publicId) => authed(`${order(publicId)}/pay`, { method: 'POST' })

/** Razorpay checkout's three values, checked on the server before the order is paid. */
export const confirmRazorpayPayment = (publicId, fields) =>
  authed(`${order(publicId)}/pay/razorpay`, { method: 'POST', body: fields })

/** The test payment page's buttons: `outcome` is 'success' or 'failure'. Resolves the order. */
export const simulatePayment = (publicId, paymentId, outcome) =>
  authed(`${order(publicId)}/pay/simulate`, { method: 'POST', body: { payment_id: paymentId, outcome } })

/**
 * Download the order's invoice (a PDF) and save it. Returns the file's name.
 * 409 invoice_not_ready until the order is paid.
 */
export async function downloadInvoice(publicId, number = '') {
  const response = await authed(`${order(publicId)}/invoice`, { raw: true })
  return saveResponse(response, invoiceName(number))
}

export const cancelOrder = (publicId, reason = '') =>
  authed(`${order(publicId)}/cancel`, { method: 'POST', body: { reason } })

/** Tests only. */
export function resetForTests() {
  refreshing = null
}
