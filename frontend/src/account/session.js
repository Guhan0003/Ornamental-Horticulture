/**
 * Who is signed in, as the whole site sees it.
 *
 * One store, read through `useSession()`, so the account button, the sign-in sheet
 * and every account page agree. It holds no network code: accountApi.js does the
 * talking and calls the setters here with what the server said.
 *
 * The access token lives only in memory, never in localStorage, where any script
 * on the page could read it. What survives a reload is the refresh cookie, which
 * page scripts cannot see at all; the store is rebuilt from it by
 * `restoreSession()` in accountApi.js.
 */
import { useSyncExternalStore } from 'react'

/**
 * A hint, not a secret: "this browser had someone signed in". Without it, every
 * visitor (most of whom have never signed in) would spend a request on every page
 * load asking the server whether they were. With it, only those who were signed
 * in ask.
 */
export const SIGNED_IN_HINT = 'stomatalworld.signedIn'

/**
 * @typedef {{public_id: string, name: string, email: string|null, phone: string|null, is_new?: boolean}} Customer
 * @typedef {{open: boolean, reason: string, next: string|null}} SignInPrompt
 * @typedef {{status: 'unknown'|'signed_in'|'signed_out', user: Customer|null, signIn: SignInPrompt}} SessionState
 */

const CLOSED = { open: false, reason: '', next: null }

/** @type {SessionState} */
let state = { status: 'unknown', user: null, signIn: CLOSED }
let accessToken = null
const listeners = new Set()

function commit(next) {
  state = next
  listeners.forEach((listener) => listener())
}

function writeHint(on) {
  try {
    if (on) localStorage.setItem(SIGNED_IN_HINT, '1')
    else localStorage.removeItem(SIGNED_IN_HINT)
  } catch {
    /* private mode: the session simply isn't restored after a reload */
  }
}

export function hasSignedInHint() {
  try {
    return localStorage.getItem(SIGNED_IN_HINT) === '1'
  } catch {
    return false
  }
}

/* ---------------- reading ---------------- */

export const subscribe = (listener) => {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export const getState = () => state

export const getAccessToken = () => accessToken

/** The session, re-rendering whoever reads it when it changes. */
export const useSession = () => useSyncExternalStore(subscribe, getState, getState)

/* ---------------- changing (called by accountApi.js) ---------------- */

/**
 * The server signed someone in, or renewed their session. `signedIn` is the
 * server's sign-in answer: `{access_token, user}`.
 */
export function setSignedIn(signedIn) {
  accessToken = signedIn.access_token
  writeHint(true)
  commit({ ...state, status: 'signed_in', user: signedIn.user })
}

/** Signed out, by choice or because the session ended. */
export function setSignedOut() {
  accessToken = null
  writeHint(false)
  commit({ ...state, status: 'signed_out', user: null })
}

/**
 * The session could not be checked (offline, or the server is down). Treated as
 * signed out for this page load, so nothing waits forever, but the hint is kept:
 * the refresh cookie may well still be good, and the next page load tries again.
 */
export function setUnreachable() {
  accessToken = null
  commit({ ...state, status: 'signed_out', user: null })
}

/** The profile changed (a new name, a verified phone): keep the store in step. */
export function updateUser(fields) {
  if (!state.user) return
  commit({ ...state, user: { ...state.user, ...fields } })
}

/* ---------------- the sign-in prompt ---------------- */

/**
 * Ask the customer to sign in, from anywhere on the site.
 *
 * `reason` is one short line saying why ("Sign in to save your address");
 * `next` is where to go once they have, if anywhere.
 */
export function openSignIn({ reason = '', next = null } = {}) {
  commit({ ...state, signIn: { open: true, reason, next } })
}

export function closeSignIn() {
  if (!state.signIn.open) return
  commit({ ...state, signIn: CLOSED })
}

/** Tests only: back to a fresh page load. */
export function resetForTests() {
  accessToken = null
  state = { status: 'unknown', user: null, signIn: CLOSED }
  listeners.clear()
}
