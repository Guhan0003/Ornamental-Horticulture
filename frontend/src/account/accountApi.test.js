// Run with `npm test`.
import assert from 'node:assert/strict'
import { beforeEach, test } from 'node:test'
import * as api from './accountApi.js'
import * as session from './session.js'

/* ---------------- a fake browser ---------------- */

const store = new Map()
globalThis.localStorage = {
  getItem: (key) => (store.has(key) ? store.get(key) : null),
  setItem: (key, value) => store.set(key, String(value)),
  removeItem: (key) => store.delete(key),
}

let calls = []
let replies = []

const json = (status, body, headers = {}) =>
  new Response(body === null ? null : JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json', ...headers },
  })

/** Queue answers, in order. Each is a Response, or a function of (url, init). */
const reply = (...responses) => replies.push(...responses)

globalThis.fetch = async (url, init = {}) => {
  calls.push({ url: String(url), ...init, headers: init.headers || {} })
  const next = replies.shift()
  if (!next) throw new Error(`unexpected fetch ${url}`)
  return typeof next === 'function' ? next(url, init) : next
}

const signedIn = (token = 'tok-1', user = { public_id: 'p1', name: 'Asha' }) => ({
  access_token: token,
  token_type: 'bearer',
  expires_in: 900,
  user,
})

beforeEach(() => {
  store.clear()
  calls = []
  replies = []
  session.resetForTests()
  api.resetForTests()
  api.timing.sleep = async () => {}
})

/* ---------------- errors ---------------- */

test('a string detail becomes the message', () => {
  assert.deepEqual(api.readDetail({ detail: 'Try again in 2 minutes.' }, 'x'), {
    message: 'Try again in 2 minutes.',
    code: null,
  })
})

test('an object detail carries its code', () => {
  assert.deepEqual(
    api.readDetail({ detail: { code: 'terms_required', message: 'Please agree.' } }, 'x'),
    { message: 'Please agree.', code: 'terms_required' },
  )
})

test('validation errors become one readable sentence', () => {
  const body = { detail: [{ msg: 'Value error, Enter a 10-digit Indian mobile number' }] }
  assert.equal(api.readDetail(body, 'x').message, 'Enter a 10-digit Indian mobile number')
})

test('no body falls back to the status line', () => {
  assert.deepEqual(api.readDetail(null, '500 Server Error'), { message: '500 Server Error', code: null })
})

/* ---------------- signing in ---------------- */

test('signing in with a code stores the session in memory, not in storage', async () => {
  reply(json(200, signedIn('tok-abc')))
  await api.verifySignInCode({ channel: 'email', destination: 'a@b.c', code: '123456', acceptTerms: true })

  assert.equal(session.getState().status, 'signed_in')
  assert.equal(session.getAccessToken(), 'tok-abc')
  assert.equal(store.get(session.SIGNED_IN_HINT), '1')
  assert.ok(![...store.values()].includes('tok-abc'), 'the token is never written to storage')
  assert.equal(calls[0].credentials, 'include', 'sign-in routes carry the refresh cookie')
  assert.deepEqual(JSON.parse(calls[0].body), {
    channel: 'email',
    destination: 'a@b.c',
    code: '123456',
    accept_terms: true,
  })
})

test('terms_required arrives as an error with its code, and nothing is signed in', async () => {
  reply(json(400, { detail: { code: 'terms_required', message: 'Please agree to the terms.' } }))
  await assert.rejects(
    api.verifySignInCode({ channel: 'email', destination: 'a@b.c', code: '1' }),
    (error) => error.status === 400 && error.code === 'terms_required',
  )
  assert.notEqual(session.getState().status, 'signed_in')
})

test('a 429 says when to try again', async () => {
  reply(json(429, { detail: 'Try again in 1 minute.' }, { 'retry-after': '42' }))
  await assert.rejects(api.sendSignInCode('email', 'a@b.c'), (error) => error.retryAfter === 42)
})

test('an unreachable server is a status-0 error with a plain sentence', async () => {
  reply(() => {
    throw new TypeError('Failed to fetch')
  })
  await assert.rejects(api.sendSignInCode('email', 'a@b.c'), (error) => error.status === 0)
})

/* ---------------- authed requests ---------------- */

test('account requests send the bearer token and no cookie', async () => {
  session.setSignedIn(signedIn('tok-1'))
  reply(json(200, { name: 'Asha' }))
  await api.getProfile()
  assert.equal(calls[0].headers.Authorization, 'Bearer tok-1')
  assert.equal(calls[0].credentials, 'omit')
})

test('an expired access token is renewed once and the request retried', async () => {
  session.setSignedIn(signedIn('old'))
  reply(json(401, { detail: 'Please sign in again' }), json(200, signedIn('new')), json(200, []))

  assert.deepEqual(await api.listAddresses(), [])
  assert.equal(calls[1].url.endsWith('/auth/refresh'), true)
  assert.equal(calls[2].headers.Authorization, 'Bearer new')
  assert.equal(session.getAccessToken(), 'new')
})

test('if renewing fails, the customer is signed out', async () => {
  session.setSignedIn(signedIn('old'))
  reply(json(401, {}), json(401, {}), json(401, {}))
  await assert.rejects(api.getProfile(), (error) => error.status === 401)
  assert.equal(session.getState().status, 'signed_out')
  assert.equal(store.has(session.SIGNED_IN_HINT), false)
})

test('callers renewing at the same moment share one request', async () => {
  reply(json(200, signedIn('shared')))
  const results = await Promise.all([api.refreshSession(), api.refreshSession(), api.refreshSession()])
  assert.deepEqual(results, [true, true, true])
  assert.equal(calls.length, 1)
})

test('a refresh that loses a race with another tab retries once and succeeds', async () => {
  reply(json(401, {}), json(200, signedIn('from-other-tab-cookie')))
  assert.equal(await api.refreshSession(), true)
  assert.equal(calls.length, 2)
})

test('being offline while renewing does not sign anyone out', async () => {
  session.setSignedIn(signedIn('old'))
  reply(() => {
    throw new TypeError('offline')
  })
  assert.equal(await api.refreshSession(), false)
  assert.equal(session.getState().status, 'signed_in')
})

/* ---------------- restoring on page load ---------------- */

test('a browser that never signed in is signed out without a request', async () => {
  assert.equal(await api.restoreSession(), false)
  assert.equal(calls.length, 0)
  assert.equal(session.getState().status, 'signed_out')
})

test('a browser that was signed in is restored from the cookie', async () => {
  store.set(session.SIGNED_IN_HINT, '1')
  reply(json(200, signedIn('restored', { public_id: 'p1', name: 'Asha' })))
  assert.equal(await api.restoreSession(), true)
  assert.equal(session.getState().user.name, 'Asha')
})

/* ---------------- signing out ---------------- */

test('signing out clears the session even if the server cannot be reached', async () => {
  session.setSignedIn(signedIn('tok'))
  reply(() => {
    throw new TypeError('offline')
  })
  await assert.rejects(api.signOut())
  assert.equal(session.getState().status, 'signed_out')
  assert.equal(session.getAccessToken(), null)
})

test('deleting the account sends the confirmation word and signs out', async () => {
  session.setSignedIn(signedIn('tok'))
  reply(new Response(null, { status: 204 }))
  await api.deleteAccount()
  assert.deepEqual(JSON.parse(calls[0].body), { confirm: 'DELETE' })
  assert.equal(session.getState().status, 'signed_out')
})

test('the data export comes back as a file with the server-given name', async () => {
  session.setSignedIn(signedIn('tok'))
  reply(
    new Response('{"profile":{}}', {
      status: 200,
      headers: { 'content-disposition': 'attachment; filename="stomatalworld-data-p1.json"' },
    }),
  )
  const { blob, filename } = await api.downloadMyData()
  assert.equal(filename, 'stomatalworld-data-p1.json')
  assert.equal(await blob.text(), '{"profile":{}}')
})

/* ---------------- the prompt ---------------- */

test('openSignIn and closeSignIn drive the sheet', () => {
  session.openSignIn({ reason: 'Sign in to save your address', next: '/account' })
  assert.deepEqual(session.getState().signIn, {
    open: true,
    reason: 'Sign in to save your address',
    next: '/account',
  })
  session.closeSignIn()
  assert.equal(session.getState().signIn.open, false)
})

test('restoring while offline settles on signed out but keeps the hint for next time', async () => {
  store.set(session.SIGNED_IN_HINT, '1')
  reply(() => {
    throw new TypeError('offline')
  })
  assert.equal(await api.restoreSession(), false)
  assert.equal(session.getState().status, 'signed_out', 'never stuck on unknown')
  assert.equal(store.get(session.SIGNED_IN_HINT), '1', 'the next page load tries again')
})
