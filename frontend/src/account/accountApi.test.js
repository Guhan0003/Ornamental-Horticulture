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

const body = (index = 0) => JSON.parse(calls[index].body)
const path = (index = 0) => new URL(calls[index].url).pathname

const SIGN_UP = {
  name: 'Asha',
  email: 'a@b.co',
  phone: '+919876543210',
  password: 'long enough',
  emailCode: '111111',
  phoneCode: '222222',
}

test('a code is asked for with its purpose, signing in by default, carrying the cookie', async () => {
  reply(json(202, { sent: true, resend_after: 60 }), json(202, { sent: true, resend_after: 60 }))
  assert.deepEqual(await api.sendCode('email', 'a@b.co'), { sent: true, resend_after: 60 })
  await api.sendCode('phone', '+919876543210', 'reset_password')

  assert.equal(path(0), '/api/v1/account/auth/otp/send')
  assert.deepEqual(body(0), { channel: 'email', destination: 'a@b.co', purpose: 'sign_in' })
  assert.deepEqual(body(1), { channel: 'phone', destination: '+919876543210', purpose: 'reset_password' })
  assert.equal(calls[0].credentials, 'include')
})

test('a sign-up code to a taken address is refused with account_exists', async () => {
  const taken = { code: 'account_exists', message: 'There’s already an account with this email. Sign in instead.' }
  reply(json(409, { detail: taken }))
  await assert.rejects(
    api.sendCode('email', 'a@b.co', 'sign_up'),
    (error) => error.status === 409 && error.code === 'account_exists' && error.message === taken.message,
  )
  assert.equal(body().purpose, 'sign_up')
})

test('signing in with a code sends only the code, and stores the session in memory, not in storage', async () => {
  reply(json(200, signedIn('tok-abc')))
  await api.verifySignInCode({ channel: 'email', destination: 'a@b.c', code: '123456', acceptTerms: true, name: 'x' })

  assert.equal(path(), '/api/v1/account/auth/otp/verify')
  assert.equal(session.getState().status, 'signed_in')
  assert.equal(session.getAccessToken(), 'tok-abc')
  assert.equal(store.get(session.SIGNED_IN_HINT), '1')
  assert.ok(![...store.values()].includes('tok-abc'), 'the token is never written to storage')
  assert.equal(calls[0].credentials, 'include', 'sign-in routes carry the refresh cookie')
  assert.deepEqual(body(), { channel: 'email', destination: 'a@b.c', code: '123456' })
})

test('signing in with a password sends the identifier and password, and signs in', async () => {
  reply(json(200, signedIn('tok-pw')))
  await api.signInWithPassword('+919876543210', 'correct horse')
  assert.equal(path(), '/api/v1/account/auth/login')
  assert.deepEqual(body(), { identifier: '+919876543210', password: 'correct horse' })
  assert.equal(calls[0].credentials, 'include')
  assert.equal(session.getAccessToken(), 'tok-pw')
})

test('a wrong password is a 401 with the server sentence, no renewal, and nothing signed in', async () => {
  const message = 'That email or mobile number and password don’t match.'
  reply(json(401, { detail: message }))
  await assert.rejects(api.signInWithPassword('a@b.co', 'nope'), (error) => error.status === 401 && error.message === message)
  assert.equal(calls.length, 1, 'no refresh is tried')
  assert.notEqual(session.getState().status, 'signed_in')
})

test('a locked-out password sign-in says when to try again', async () => {
  reply(json(429, { detail: 'Try again in 15 minutes.' }, { 'retry-after': '900' }))
  await assert.rejects(
    api.signInWithPassword('a@b.co', 'nope'),
    (error) => error.status === 429 && error.retryAfter === 900 && error.message === 'Try again in 15 minutes.',
  )
})

test('signing up sends every field under the server names, and signs in', async () => {
  reply(json(200, signedIn('tok-new', { public_id: 'p2', name: 'Asha', is_new: true })))
  await api.signUp({ ...SIGN_UP, acceptTerms: true })
  assert.equal(path(), '/api/v1/account/auth/signup')
  assert.deepEqual(body(), {
    name: 'Asha',
    email: 'a@b.co',
    phone: '+919876543210',
    password: 'long enough',
    email_code: '111111',
    phone_code: '222222',
    accept_terms: true,
  })
  assert.equal(calls[0].credentials, 'include')
  assert.equal(session.getState().user.is_new, true)
})

for (const code of ['wrong_email_code', 'wrong_phone_code', 'terms_required']) {
  test(`a sign-up refused with ${code} arrives with that code, and nothing is signed in`, async () => {
    reply(json(400, { detail: { code, message: 'No.' } }))
    await assert.rejects(
      api.signUp(SIGN_UP),
      (error) => error.status === 400 && error.code === code && error.message === 'No.',
    )
    assert.equal(body().accept_terms, false, 'the terms are not agreed unless said')
    assert.notEqual(session.getState().status, 'signed_in')
  })
}

test('a sign-up to an address taken meanwhile is a 409 account_exists', async () => {
  reply(json(409, { detail: { code: 'account_exists', message: 'Taken.' } }))
  await assert.rejects(api.signUp(SIGN_UP), (error) => error.status === 409 && error.code === 'account_exists')
})

test('resetting the password sends the code and the new password, and signs in', async () => {
  reply(json(200, signedIn('tok-reset')))
  await api.resetPassword({ channel: 'phone', destination: '+919876543210', code: '123456', password: 'new password' })
  assert.equal(path(), '/api/v1/account/auth/password/reset')
  assert.deepEqual(body(), { channel: 'phone', destination: '+919876543210', code: '123456', password: 'new password' })
  assert.equal(calls[0].credentials, 'include')
  assert.equal(session.getAccessToken(), 'tok-reset')
})

test('a bad reset code is a 400, and nothing is signed in', async () => {
  reply(json(400, { detail: 'That code isn’t right, or it has expired. Ask for a new one.' }))
  await assert.rejects(
    api.resetPassword({ channel: 'email', destination: 'a@b.co', code: '000000', password: 'new password' }),
    (error) => error.status === 400 && error.code === null,
  )
  assert.notEqual(session.getState().status, 'signed_in')
})

test('a 429 says when to try again', async () => {
  reply(json(429, { detail: 'Try again in 1 minute.' }, { 'retry-after': '42' }))
  await assert.rejects(api.sendCode('email', 'a@b.c'), (error) => error.retryAfter === 42)
})

test('an unreachable server is a status-0 error with a plain sentence', async () => {
  reply(() => {
    throw new TypeError('Failed to fetch')
  })
  await assert.rejects(api.sendCode('email', 'a@b.c'), (error) => error.status === 0)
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
