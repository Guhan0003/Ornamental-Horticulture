// Run with `npm test`.
import assert from 'node:assert/strict'
import { describe, test } from 'node:test'
import {
  ACCOUNT_EXISTS,
  CHOOSE,
  CODE,
  CODE_LENGTH,
  DONE,
  FORGOT,
  MESSAGES,
  PASSWORD,
  RESET,
  SIGNUP,
  SIGNUP_CODES,
  TERMS,
  WITH_GOOGLE,
  checkDestination,
  checkPassword,
  checkSignUp,
  clockUntil,
  describeDestination,
  destinationFor,
  errorFor,
  formatWait,
  identifierText,
  initialState,
  modeAllowed,
  modeFromUrl,
  noAccountNote,
  parseIdentifier,
  readProblem,
  reduce,
  resendLeft,
  safeNext,
  secondsLeft,
  sendLeft,
  signupResendLeft,
  waitAnnouncement,
  waitKey,
} from './flow.js'
import { ALL_SIGN_IN_METHODS, SIGN_IN_METHODS } from './methods.js'

const T0 = 1_700_000_000_000

/** Run events through the reducer, in order. */
const run = (state, ...events) => events.reduce(reduce, state)

/** A server error shaped like ApiError. */
const apiError = (status, message, extra = {}) => Object.assign(new Error(message), { status, ...extra })

const WRONG_CODE = 'That code isn’t right, or it has expired. Ask for a new one.'
const SIX = '123456'
const OTHER_SIX = '654321'

/** Answer whatever is pending. */
const answer = (state, event) => run(state, { id: state.pending.id, now: T0, ...event })
const fail = (state, error, now = T0) => answer(state, { type: 'failed', error, now })
const signIn = (state, user = { public_id: 'p1', name: 'Asha' }) => answer(state, { type: 'signed-in', user })

/* ---- sign in with a code ---- */

const codeMode = () => run(initialState(), { type: 'mode', to: 'code' })
const emailTyped = (email = 'asha@example.com') => run(codeMode(), { type: 'email', value: email })

/** Email typed, code asked for and sent: on the code step with a 60-second wait. */
function onCodeStep(email = 'asha@example.com') {
  const asked = run(emailTyped(email), { type: 'send', now: T0 })
  return answer(asked, { type: 'sent', resendAfter: 60 })
}

/* ---- sign in with a password ---- */

const passwordTyped = (identifier = 'asha@example.com', password = 'correct horse') =>
  run(initialState(), { type: 'identifier', value: identifier }, { type: 'password', value: password })

/* ---- sign up ---- */

const DETAILS = { name: 'Asha Rao', email: 'asha@example.com', phone: '9876543210', password: 'long enough' }

function signUpTyped(details = DETAILS, agreed = true) {
  return run(
    initialState(),
    { type: 'mode', to: 'sign-up' },
    { type: 'name', value: details.name },
    { type: 'email', value: details.email },
    { type: 'phone', value: details.phone },
    { type: 'password', value: details.password },
    { type: 'agree', value: agreed },
  )
}

const bothSent = (state) =>
  answer(state, {
    type: 'signup-sent',
    results: [
      { channel: 'email', resendAfter: 60 },
      { channel: 'phone', resendAfter: 60 },
    ],
  })

/** Both codes sent: on the codes step, nothing typed. */
const onCodesStep = () => bothSent(run(signUpTyped(), { type: 'submit', now: T0 }))

/** Both codes typed: the sign-up is on its way. */
const signingUp = () =>
  run(
    onCodesStep(),
    { type: 'signup-code', channel: 'email', value: SIX },
    { type: 'signup-code', channel: 'phone', value: OTHER_SIX },
  )

/* ---- forgot password ---- */

const forgotTyped = (identifier = 'asha@example.com') =>
  run(initialState(), { type: 'mode', to: 'forgot' }, { type: 'identifier', value: identifier })

function onResetStep(identifier = 'asha@example.com') {
  const asked = run(forgotTyped(identifier), { type: 'submit', now: T0 })
  return answer(asked, { type: 'sent', resendAfter: 60 })
}

/* ================================================================ */

describe('destinations', () => {
  test('an email is trimmed; a phone gets +91', () => {
    assert.equal(destinationFor('email', { email: '  asha@example.com ' }), 'asha@example.com')
    assert.equal(destinationFor('phone', { phone: '9876543210' }), '+919876543210')
  })

  test('obvious mistakes are caught before a request', () => {
    assert.equal(checkDestination('email', { email: 'asha@example.com' }), null)
    assert.equal(checkDestination('email', { email: 'asha' }), MESSAGES.email)
    assert.equal(checkDestination('email', { email: 'asha@ex ample.com' }), MESSAGES.email)
    assert.equal(checkDestination('phone', { phone: '9876543210' }), null)
    assert.equal(checkDestination('phone', { phone: '5876543210' }), MESSAGES.phone)
    assert.equal(checkDestination('phone', { phone: '98765' }), MESSAGES.phone)
  })

  test('a phone is shown the way it is read aloud', () => {
    assert.equal(describeDestination({ channel: 'phone', destination: '+919876543210' }), '+91 98765 43210')
    assert.equal(describeDestination({ channel: 'email', destination: 'asha@example.com' }), 'asha@example.com')
    assert.equal(describeDestination(null), '')
  })

  test('"email or mobile" is read as the server reads it', () => {
    assert.deepEqual(parseIdentifier(' Asha@Example.com '), { channel: 'email', destination: 'Asha@Example.com' })
    for (const phone of ['9876543210', '98765 43210', '098765-43210', '+91 98765 43210', '919876543210']) {
      assert.deepEqual(parseIdentifier(phone), { channel: 'phone', destination: '+919876543210' }, phone)
    }
    for (const bad of ['', '   ', 'asha', 'asha@', '5876543210', '98765', '98765432101', 'asha 98765 43210', null]) {
      assert.equal(parseIdentifier(bad), null, JSON.stringify(bad))
    }
  })

  test('a destination goes back into a box as the customer would type it', () => {
    assert.equal(identifierText('phone', '+919876543210'), '9876543210')
    assert.equal(identifierText('email', 'asha@example.com'), 'asha@example.com')
  })
})

describe('the password rule', () => {
  test('8 to 72, as the server counts', () => {
    assert.equal(checkPassword('1234567'), MESSAGES.password)
    assert.equal(checkPassword('12345678'), null)
    assert.equal(checkPassword('a'.repeat(72)), null)
    assert.equal(checkPassword('a'.repeat(73)), MESSAGES.password)
    assert.equal(checkPassword(''), MESSAGES.password)
  })

  test('the upper bound is in UTF-8 bytes, the lower in characters', () => {
    // Devanagari letters are 3 bytes each: 24 is 72 bytes, 25 is 75.
    assert.equal(checkPassword('अ'.repeat(24)), null)
    assert.equal(checkPassword('अ'.repeat(25)), MESSAGES.password)
    // Eight emoji are eight characters (sixteen UTF-16 units, 32 bytes).
    assert.equal(checkPassword('🌱'.repeat(8)), null)
    assert.equal(checkPassword('🌱'.repeat(7)), MESSAGES.password)
    assert.equal(checkPassword('🌱'.repeat(19)), MESSAGES.password)
  })

  test('the sign-up form is checked field by field, top to bottom', () => {
    const fine = { ...DETAILS, agreed: true }
    assert.equal(checkSignUp(fine), null)
    assert.deepEqual(checkSignUp({ ...fine, name: '  ' }), { field: 'name', message: MESSAGES.name })
    assert.deepEqual(checkSignUp({ ...fine, email: 'asha' }), { field: 'email', message: MESSAGES.email })
    assert.deepEqual(checkSignUp({ ...fine, phone: '12345' }), { field: 'phone', message: MESSAGES.phone })
    assert.deepEqual(checkSignUp({ ...fine, password: 'short' }), { field: 'password', message: MESSAGES.password })
    assert.deepEqual(checkSignUp({ ...fine, agreed: false }), { field: 'terms', message: MESSAGES.terms })
    assert.equal(checkSignUp({ ...fine, name: '', email: '' }).field, 'name')
  })
})

describe('signing in with a password', () => {
  test('the flow starts here, with nothing typed', () => {
    const state = initialState()
    assert.equal(state.step, PASSWORD)
    assert.equal(state.identifier, '')
    assert.equal(state.password, '')
    assert.equal(state.pending, null)
  })

  test('something that is neither an email nor a mobile is caught by its box', () => {
    const state = run(passwordTyped('asha'), { type: 'submit', now: T0 })
    assert.equal(state.pending, null)
    assert.equal(errorFor(state, 'identifier'), MESSAGES.identifier)
    // and typing there again clears it
    assert.equal(run(state, { type: 'identifier', value: 'asha@' }).error, null)
  })

  test('an empty password is caught by its box', () => {
    const state = run(passwordTyped('asha@example.com', ''), { type: 'submit', now: T0 })
    assert.equal(state.pending, null)
    assert.equal(errorFor(state, 'password'), MESSAGES.passwordMissing)
  })

  test('the request carries the email, or the mobile as +91 and ten digits', () => {
    const byEmail = run(passwordTyped(' asha@example.com '), { type: 'submit', now: T0 })
    assert.deepEqual(byEmail.pending.request, { call: 'login', identifier: 'asha@example.com', password: 'correct horse' })
    assert.equal(byEmail.pending.kind, 'login')
    const byPhone = run(passwordTyped('098765 43210'), { type: 'login', now: T0 })
    assert.equal(byPhone.pending.request.identifier, '+919876543210')
  })

  test('the password is sent exactly as typed', () => {
    const state = run(passwordTyped('asha@example.com', '  spaced out  '), { type: 'submit', now: T0 })
    assert.equal(state.pending.request.password, '  spaced out  ')
  })

  test('a second press while signing in does not send twice', () => {
    const once = run(passwordTyped(), { type: 'submit', now: T0 })
    assert.equal(run(once, { type: 'submit', now: T0 }), once)
  })

  test('the right password signs in, and the password is not kept', () => {
    const user = { public_id: 'p1', name: 'Asha' }
    const state = signIn(run(passwordTyped(), { type: 'submit', now: T0 }), user)
    assert.equal(state.step, DONE)
    assert.equal(state.user, user)
    assert.equal(state.password, '')
  })

  test('a mismatch empties the password box, says so there, and keeps who they are', () => {
    const message = 'That email or mobile number and password don’t match.'
    const state = fail(run(passwordTyped(), { type: 'submit', now: T0 }), apiError(401, message))
    assert.equal(state.step, PASSWORD)
    assert.equal(state.password, '')
    assert.equal(state.identifier, 'asha@example.com')
    assert.equal(errorFor(state, 'password'), message)
  })

  test('too many tries counts down on the button, for that account only', () => {
    const locked = apiError(429, 'Try again in 15 minutes.', { retryAfter: 900 })
    const state = fail(run(passwordTyped(), { type: 'submit', now: T0 }), locked)
    assert.equal(errorFor(state, null), locked.message)
    assert.equal(sendLeft(state, T0), 900)
    // the same account typed another way is the same account
    assert.equal(sendLeft(run(state, { type: 'identifier', value: 'ASHA@example.com' }), T0), 900)
    assert.equal(run(state, { type: 'submit', now: T0 + 1000 }).pending, null)
    // another account is not held up
    assert.equal(sendLeft(run(state, { type: 'identifier', value: 'ravi@example.com' }), T0), 0)
    // and once it is over, it goes
    assert.equal(run(state, { type: 'password', value: 'x' }, { type: 'submit', now: T0 + 900_000 }).pending.kind, 'login')
  })

  test('an identifier the server cannot read is shown by its box', () => {
    const state = fail(run(passwordTyped(), { type: 'submit', now: T0 }), apiError(422, MESSAGES.identifier))
    assert.equal(errorFor(state, 'identifier'), MESSAGES.identifier)
  })

  test('a blocked account is a general error', () => {
    const state = fail(run(passwordTyped(), { type: 'submit', now: T0 }), apiError(403, 'This account can’t sign in'))
    assert.equal(errorFor(state, null), 'This account can’t sign in')
    assert.equal(state.password, 'correct horse')
  })
})

describe('switching between the ways in', () => {
  test('each mode starts on its own step', () => {
    for (const [to, step] of [
      ['code', CHOOSE],
      ['sign-up', SIGNUP],
      ['forgot', FORGOT],
      ['sign-in', PASSWORD],
    ]) {
      assert.equal(run(initialState(), { type: 'mode', to }).step, step, to)
    }
  })

  test('an unknown mode does nothing', () => {
    const state = initialState()
    assert.equal(run(state, { type: 'mode', to: 'magic' }), state)
    assert.equal(run(state, { type: 'mode', to: 'constructor' }), state)
  })

  test('an email typed to sign in goes to the code step’s email box', () => {
    const state = run(passwordTyped('asha@example.com'), { type: 'mode', to: 'code' })
    assert.equal(state.step, CHOOSE)
    assert.equal(state.channel, 'email')
    assert.equal(state.email, 'asha@example.com')
  })

  test('a mobile typed to sign in goes to the code step’s phone box, as ten digits', () => {
    const state = run(passwordTyped('+91 98765 43210'), { type: 'mode', to: 'code' })
    assert.equal(state.channel, 'phone')
    assert.equal(state.phone, '9876543210')
  })

  test('to make an account, an email or mobile typed to sign in fills its own box', () => {
    const byEmail = run(passwordTyped('asha@example.com'), { type: 'mode', to: 'sign-up' })
    assert.equal(byEmail.email, 'asha@example.com')
    assert.equal(byEmail.phone, '')
    const byPhone = run(passwordTyped('9876543210'), { type: 'mode', to: 'sign-up' })
    assert.equal(byPhone.phone, '9876543210')
    assert.equal(byPhone.email, '')
  })

  test('back to signing in, the email or mobile comes along', () => {
    assert.equal(run(emailTyped('ravi@example.com'), { type: 'mode', to: 'sign-in' }).identifier, 'ravi@example.com')
    const fromPhone = run(codeMode(), { type: 'channel', channel: 'phone' }, { type: 'phone', value: '9876543210' }, { type: 'mode', to: 'sign-in' })
    assert.equal(fromPhone.identifier, '9876543210')
    // from sign-up, the email first
    assert.equal(run(signUpTyped(), { type: 'mode', to: 'sign-in' }).identifier, 'asha@example.com')
  })

  test('forgot password keeps the email or mobile', () => {
    const state = run(passwordTyped('asha@example.com'), { type: 'mode', to: 'forgot' })
    assert.equal(state.step, FORGOT)
    assert.equal(state.identifier, 'asha@example.com')
  })

  test('nothing typed leaves the other boxes as they were', () => {
    const typed = run(signUpTyped(), { type: 'mode', to: 'sign-in' }, { type: 'identifier', value: '' })
    const back = run(typed, { type: 'mode', to: 'sign-up' })
    assert.equal(back.email, 'asha@example.com')
    assert.equal(back.phone, '9876543210')
  })

  test('the password never travels, but the name and the agreement do', () => {
    const state = run(signUpTyped(), { type: 'mode', to: 'sign-in' })
    assert.equal(state.password, '')
    const back = run(state, { type: 'mode', to: 'sign-up' })
    assert.equal(back.name, 'Asha Rao')
    assert.equal(back.agreed, true)
  })

  test('switching clears an error', () => {
    const state = run(passwordTyped('asha'), { type: 'submit', now: T0 }, { type: 'mode', to: 'code' })
    assert.equal(state.error, null)
  })

  test('a sign-in on its way cannot be walked away from', () => {
    const signingIn = run(passwordTyped(), { type: 'submit', now: T0 })
    assert.equal(run(signingIn, { type: 'mode', to: 'sign-up' }), signingIn)
  })

  test('a code still on its way is dropped, and its answer ignored', () => {
    const asked = run(emailTyped(), { type: 'send', now: T0 })
    const id = asked.pending.id
    const switched = run(asked, { type: 'mode', to: 'sign-in' })
    assert.equal(switched.pending, null)
    assert.equal(run(switched, { type: 'sent', id, resendAfter: 60, now: T0 }), switched)
    assert.equal(run(switched, { type: 'failed', id, error: apiError(429, 'x'), now: T0 }), switched)
  })
})

describe('signing in with a code', () => {
  test('starts with email selected', () => {
    const state = codeMode()
    assert.equal(state.step, CHOOSE)
    assert.equal(state.channel, 'email')
    assert.equal(state.pending, null)
  })

  test('the channel toggles between email and phone, and nothing else', () => {
    assert.equal(run(codeMode(), { type: 'channel', channel: 'phone' }).channel, 'phone')
    assert.equal(run(codeMode(), { type: 'channel', channel: 'fax' }).channel, 'email')
    // and only on this step
    assert.equal(run(initialState(), { type: 'channel', channel: 'phone' }).channel, 'email')
  })

  test('send with a bad email shows the error by the field, and asks nothing', () => {
    const state = run(codeMode(), { type: 'email', value: 'nope' }, { type: 'send', now: T0 })
    assert.equal(state.pending, null)
    assert.equal(errorFor(state, 'destination'), MESSAGES.email)
  })

  test('typing again clears a field error', () => {
    const state = run(codeMode(), { type: 'email', value: 'nope' }, { type: 'send', now: T0 }, { type: 'email', value: 'nope@' })
    assert.equal(state.error, null)
  })

  test('send asks for a sign-in code to the typed destination', () => {
    const state = run(emailTyped(' Asha@Example.com '), { type: 'send', now: T0 })
    assert.deepEqual(state.pending.request, {
      call: 'send',
      channel: 'email',
      destination: 'Asha@Example.com',
      purpose: 'sign_in',
    })
    assert.equal(state.pending.kind, 'send')
  })

  test('a phone is sent as +91 and ten digits', () => {
    const state = run(
      codeMode(),
      { type: 'channel', channel: 'phone' },
      { type: 'phone', value: '9876543210' },
      { type: 'submit', now: T0 },
    )
    assert.deepEqual(state.pending.request, {
      call: 'send',
      channel: 'phone',
      destination: '+919876543210',
      purpose: 'sign_in',
    })
  })

  test('a second press while sending does not send twice', () => {
    const once = run(emailTyped(), { type: 'send', now: T0 })
    assert.equal(run(once, { type: 'send', now: T0 }), once)
  })

  test('once sent, the code step starts with the countdown', () => {
    const state = onCodeStep()
    assert.equal(state.step, CODE)
    assert.deepEqual(state.sentTo, { channel: 'email', destination: 'asha@example.com' })
    assert.equal(resendLeft(state, T0), 60)
    assert.equal(resendLeft(state, T0 + 59_001), 1)
    assert.equal(resendLeft(state, T0 + 60_000), 0)
  })

  test('the channel cannot change mid-request', () => {
    const sending = run(emailTyped(), { type: 'send', now: T0 })
    assert.equal(run(sending, { type: 'channel', channel: 'phone' }), sending)
  })

  test('only digits are kept, up to the length', () => {
    const state = run(onCodeStep(), { type: 'code', value: '12 3-4' })
    assert.equal(state.code, '1234')
    assert.equal(state.pending, null)
  })

  test('the last digit submits it, with the code alone', () => {
    const state = run(onCodeStep(), { type: 'code', value: SIX })
    assert.equal(state.code.length, CODE_LENGTH)
    assert.deepEqual(state.pending.request, {
      call: 'verify',
      channel: 'email',
      destination: 'asha@example.com',
      code: SIX,
    })
  })

  test('a pasted code with spaces still submits whole', () => {
    const state = run(onCodeStep(), { type: 'code', value: '123 456' })
    assert.equal(state.pending?.request.code, SIX)
  })

  test('typing is ignored while the code is being checked', () => {
    const checking = run(onCodeStep(), { type: 'code', value: SIX })
    assert.equal(run(checking, { type: 'code', value: '1' }), checking)
  })

  test('verify with a short code says how long it should be', () => {
    const state = run(onCodeStep(), { type: 'code', value: '123' }, { type: 'verify' })
    assert.equal(state.pending, null)
    assert.equal(errorFor(state, 'code'), MESSAGES.code)
  })

  test('a wrong code empties the box and says why, by the box', () => {
    const state = fail(run(onCodeStep(), { type: 'code', value: SIX }), apiError(400, WRONG_CODE))
    assert.equal(state.step, CODE)
    assert.equal(state.code, '')
    assert.equal(errorFor(state, 'code'), WRONG_CODE)
    assert.equal(run(state, { type: 'code', value: '1' }).error, null)
  })

  test('a code never makes an account: no account is the same wrong-code answer, and no terms step', () => {
    const state = fail(
      run(onCodeStep(), { type: 'code', value: SIX }),
      apiError(400, WRONG_CODE, { code: 'terms_required' }),
    )
    assert.equal(state.step, CODE)
    assert.notEqual(state.step, TERMS)
    assert.equal(errorFor(state, 'code'), WRONG_CODE)
  })

  test('the right code signs in', () => {
    const user = { public_id: 'p1', name: 'Asha' }
    const state = signIn(run(onCodeStep(), { type: 'code', value: SIX }), user)
    assert.equal(state.step, DONE)
    assert.equal(state.user, user)
    assert.equal(state.pending, null)
  })

  test('a network failure keeps the code and shows a general error', () => {
    const offline = apiError(0, 'Could not reach the server. Check your connection and try again.')
    const state = fail(run(onCodeStep(), { type: 'code', value: SIX }), offline)
    assert.equal(state.step, CODE)
    assert.equal(state.code, SIX)
    assert.equal(errorFor(state, null), offline.message)
    assert.equal(run(state, { type: 'verify' }).pending.kind, 'verify')
  })

  test('from the code step, "create an account" brings the address along', () => {
    const state = run(onCodeStep(), { type: 'mode', to: 'sign-up' })
    assert.equal(state.step, SIGNUP)
    assert.equal(state.email, 'asha@example.com')
    assert.equal(state.sentTo, null)
  })
})

describe('resending a code', () => {
  test('resend is refused until the countdown ends', () => {
    const state = onCodeStep()
    assert.equal(run(state, { type: 'resend', now: T0 + 30_000 }), state)
    const resending = run(state, { type: 'resend', now: T0 + 60_000 })
    assert.equal(resending.pending.kind, 'resend')
    assert.deepEqual(resending.pending.request, {
      call: 'send',
      channel: 'email',
      destination: 'asha@example.com',
      purpose: 'sign_in',
    })
  })

  test('a resent code restarts the countdown and says so', () => {
    const resending = run(onCodeStep(), { type: 'code', value: '12' }, { type: 'resend', now: T0 + 61_000 })
    const state = answer(resending, { type: 'sent', resendAfter: 60, now: T0 + 61_000 })
    assert.equal(state.step, CODE)
    assert.equal(state.code, '')
    assert.equal(state.notice, MESSAGES.resent)
    assert.equal(resendLeft(state, T0 + 61_000), 60)
  })

  test('a 429 counts down from Retry-After', () => {
    const resending = run(onCodeStep(), { type: 'resend', now: T0 + 60_000 })
    const tooMany = apiError(429, 'Too many codes asked for. Try again in 15 minutes.', { retryAfter: 900 })
    const state = fail(resending, tooMany, T0 + 60_000)
    assert.equal(state.step, CODE)
    assert.equal(errorFor(state, null), tooMany.message)
    assert.equal(resendLeft(state, T0 + 60_000), 900)
  })

  test('a 429 on the first send disables send for that destination only', () => {
    const asked = run(emailTyped(), { type: 'send', now: T0 })
    const state = fail(asked, apiError(429, 'Too many codes asked for. Try again in 1 minute.', { retryAfter: 42 }))
    assert.equal(state.step, CHOOSE)
    assert.equal(sendLeft(state, T0), 42)
    assert.equal(run(state, { type: 'send', now: T0 + 1000 }), state)
    assert.equal(sendLeft(run(state, { type: 'email', value: 'ravi@example.com' }), T0), 0)
    assert.equal(run(state, { type: 'send', now: T0 + 42_000 }).pending.kind, 'send')
  })

  test('a 429 without Retry-After shows the message and does not invent a wait', () => {
    const state = fail(run(emailTyped(), { type: 'send', now: T0 }), apiError(429, 'Too many codes asked for.'))
    assert.equal(sendLeft(state, T0), 0)
    assert.equal(errorFor(state, null), 'Too many codes asked for.')
  })

  test('changing, then sending to the same place again, goes back to the code already sent', () => {
    const back = run(onCodeStep(), { type: 'change' }, { type: 'send', now: T0 + 10_000 })
    assert.equal(back.step, CODE)
    assert.equal(back.pending, null)
    assert.equal(back.notice, MESSAGES.alreadySent)
    assert.deepEqual(back.sentTo, { channel: 'email', destination: 'asha@example.com' })
  })

  test('the same address in other capitals counts as the same place', () => {
    const back = run(onCodeStep(), { type: 'change' }, { type: 'email', value: 'ASHA@example.com' }, { type: 'send', now: T0 })
    assert.equal(back.step, CODE)
  })

  test('a sign-in code and a reset code to the same address are counted apart', () => {
    const state = run(onCodeStep(), { type: 'mode', to: 'forgot' })
    assert.equal(state.identifier, 'asha@example.com')
    assert.equal(sendLeft(state, T0), 0)
    assert.equal(run(state, { type: 'submit', now: T0 }).pending.request.purpose, 'reset_password')
  })
})

describe('changing the destination', () => {
  test('change goes back with what was typed still there', () => {
    const state = run(onCodeStep(), { type: 'code', value: '12' }, { type: 'change' })
    assert.equal(state.step, CHOOSE)
    assert.equal(state.email, 'asha@example.com')
    assert.equal(state.code, '')
    assert.equal(state.sentTo, null)
  })

  test('an answer that arrives after change is ignored', () => {
    const checking = run(onCodeStep(), { type: 'code', value: SIX })
    const id = checking.pending.id
    const changed = run(checking, { type: 'change' })
    assert.equal(run(changed, { type: 'signed-in', id, user: { name: 'Asha' } }), changed)
    assert.equal(run(changed, { type: 'failed', id, error: apiError(400, 'x'), now: T0 }), changed)
  })

  test('an old send answering after a new one is ignored', () => {
    const first = run(emailTyped(), { type: 'send', now: T0 })
    const oldId = first.pending.id
    const second = run(
      first,
      { type: 'mode', to: 'sign-in' },
      { type: 'mode', to: 'code' },
      { type: 'email', value: 'ravi@example.com' },
      { type: 'send', now: T0 },
    )
    assert.notEqual(second.pending.id, oldId)
    assert.equal(run(second, { type: 'sent', id: oldId, resendAfter: 60, now: T0 }), second)
  })

  test('change does nothing where there is nowhere to go back to', () => {
    const state = initialState()
    assert.equal(run(state, { type: 'change' }), state)
  })
})

describe('creating an account', () => {
  test('each missing or wrong field is caught by its box, before any request', () => {
    for (const [patch, agreed, field, message] of [
      [{ name: ' ' }, true, 'name', MESSAGES.name],
      [{ email: 'asha' }, true, 'email', MESSAGES.email],
      [{ phone: '12345' }, true, 'phone', MESSAGES.phone],
      [{ password: '1234567' }, true, 'password', MESSAGES.password],
      [{ password: 'अ'.repeat(25) }, true, 'password', MESSAGES.password],
      [{}, false, 'terms', MESSAGES.terms],
    ]) {
      const state = run(signUpTyped({ ...DETAILS, ...patch }, agreed), { type: 'submit', now: T0 })
      assert.equal(state.pending, null, field)
      assert.equal(state.step, SIGNUP, field)
      assert.equal(errorFor(state, field), message, field)
    }
  })

  test('fixing a field clears its error', () => {
    const state = run(signUpTyped({ ...DETAILS, name: '' }), { type: 'submit', now: T0 })
    assert.equal(run(state, { type: 'name', value: 'A' }).error, null)
    const terms = run(signUpTyped(DETAILS, false), { type: 'submit', now: T0 })
    assert.equal(run(terms, { type: 'agree', value: true }).error, null)
  })

  test('the name is cut to what the server takes', () => {
    assert.equal(run(signUpTyped(), { type: 'name', value: 'a'.repeat(200) }).name.length, 120)
  })

  test('"Create account" asks for a sign-up code to the email and another to the mobile', () => {
    const state = run(signUpTyped({ ...DETAILS, email: ' asha@example.com ' }), { type: 'submit', now: T0 })
    assert.equal(state.pending.kind, 'signup-send')
    assert.deepEqual(state.pending.request, {
      call: 'send-signup',
      sends: [
        { channel: 'email', destination: 'asha@example.com' },
        { channel: 'phone', destination: '+919876543210' },
      ],
    })
    // a second press does not send again
    assert.equal(run(state, { type: 'submit', now: T0 }), state)
  })

  test('both codes out goes on to the codes, each with its own countdown', () => {
    const state = onCodesStep()
    assert.equal(state.step, SIGNUP_CODES)
    assert.deepEqual(state.signupSentTo, { email: 'asha@example.com', phone: '+919876543210' })
    assert.equal(signupResendLeft(state, 'email', T0), 60)
    assert.equal(signupResendLeft(state, 'phone', T0), 60)
    assert.equal(state.error, null)
  })

  test('a taken email stays on the form, says so by the email, and offers to sign in with it', () => {
    const taken = apiError(409, 'There’s already an account with this email. Sign in instead.', { code: ACCOUNT_EXISTS })
    const asked = run(signUpTyped(), { type: 'submit', now: T0 })
    const state = answer(asked, {
      type: 'signup-sent',
      results: [
        { channel: 'email', error: taken },
        { channel: 'phone', resendAfter: 60 },
      ],
    })
    assert.equal(state.step, SIGNUP)
    assert.equal(errorFor(state, 'email'), taken.message)
    assert.equal(state.error.code, ACCOUNT_EXISTS)
    assert.equal(state.error.identifier, 'asha@example.com')

    const signingIn = run(state, { type: 'mode', to: 'sign-in', identifier: state.error.identifier })
    assert.equal(signingIn.step, PASSWORD)
    assert.equal(signingIn.identifier, 'asha@example.com')
    assert.equal(signingIn.error, null)
  })

  test('a taken mobile offers to sign in with the ten digits', () => {
    const taken = apiError(409, 'There’s already an account with this mobile number. Sign in instead.', {
      code: ACCOUNT_EXISTS,
    })
    const state = answer(run(signUpTyped(), { type: 'submit', now: T0 }), {
      type: 'signup-sent',
      results: [
        { channel: 'email', resendAfter: 60 },
        { channel: 'phone', error: taken },
      ],
    })
    assert.equal(errorFor(state, 'phone'), taken.message)
    assert.equal(state.error.identifier, '9876543210')
    assert.equal(run(state, { type: 'mode', to: 'sign-in', identifier: state.error.identifier }).identifier, '9876543210')
  })

  test('a taken address is shown before any other refusal', () => {
    const taken = apiError(409, 'taken', { code: ACCOUNT_EXISTS })
    const state = answer(run(signUpTyped(), { type: 'submit', now: T0 }), {
      type: 'signup-sent',
      results: [
        { channel: 'email', error: apiError(503, 'We couldn’t send the code just now.') },
        { channel: 'phone', error: taken },
      ],
    })
    assert.equal(state.error.code, ACCOUNT_EXISTS)
    assert.equal(state.error.field, 'phone')
  })

  test('a code that did go out is remembered: pressing again sends only the other', () => {
    const state = answer(run(signUpTyped(), { type: 'submit', now: T0 }), {
      type: 'signup-sent',
      results: [
        { channel: 'email', resendAfter: 60 },
        { channel: 'phone', error: apiError(503, 'We couldn’t send the code just now.') },
      ],
    })
    assert.equal(state.step, SIGNUP)
    assert.equal(errorFor(state, null), 'We couldn’t send the code just now.')
    const again = run(state, { type: 'submit', now: T0 + 5000 })
    assert.deepEqual(again.pending.request.sends, [{ channel: 'phone', destination: '+919876543210' }])
    const codes = answer(again, { type: 'signup-sent', results: [{ channel: 'phone', resendAfter: 60 }] })
    assert.equal(codes.step, SIGNUP_CODES)
  })

  test('a mobile the server cannot use is shown by the mobile box', () => {
    const state = answer(run(signUpTyped(), { type: 'submit', now: T0 }), {
      type: 'signup-sent',
      results: [
        { channel: 'email', resendAfter: 60 },
        { channel: 'phone', error: apiError(422, MESSAGES.phone) },
      ],
    })
    assert.equal(errorFor(state, 'phone'), MESSAGES.phone)
  })

  test('too many codes counts down on the button', () => {
    const tooMany = apiError(429, 'Try again in 2 minutes.', { retryAfter: 120 })
    const state = answer(run(signUpTyped(), { type: 'submit', now: T0 }), {
      type: 'signup-sent',
      results: [
        { channel: 'email', error: tooMany },
        { channel: 'phone', resendAfter: 60 },
      ],
    })
    assert.equal(sendLeft(state, T0), 120)
    assert.equal(run(state, { type: 'submit', now: T0 + 1000 }).pending, null)
    assert.deepEqual(run(state, { type: 'submit', now: T0 + 120_000 }).pending.request.sends, [
      { channel: 'email', destination: 'asha@example.com' },
    ])
  })

  test('an answer to an abandoned sign-up is ignored', () => {
    const asked = run(signUpTyped(), { type: 'submit', now: T0 })
    const id = asked.pending.id
    const left = run(asked, { type: 'mode', to: 'sign-in' })
    assert.equal(run(left, { type: 'signup-sent', id, results: [], now: T0 }), left)
  })
})

describe('the two sign-up codes', () => {
  test('one code alone does not send anything', () => {
    const state = run(onCodesStep(), { type: 'signup-code', channel: 'email', value: SIX })
    assert.equal(state.emailCode, SIX)
    assert.equal(state.pending, null)
  })

  test('the last digit of the second code makes the account, with everything', () => {
    const state = signingUp()
    assert.equal(state.pending.kind, 'signup')
    assert.deepEqual(state.pending.request, {
      call: 'signup',
      name: 'Asha Rao',
      email: 'asha@example.com',
      phone: '+919876543210',
      password: 'long enough',
      emailCode: SIX,
      phoneCode: OTHER_SIX,
      acceptTerms: true,
    })
  })

  test('pressing the button with a code short says which', () => {
    const noEmail = run(onCodesStep(), { type: 'submit', now: T0 })
    assert.equal(errorFor(noEmail, 'email-code'), MESSAGES.code)
    const noPhone = run(onCodesStep(), { type: 'signup-code', channel: 'email', value: SIX }, { type: 'submit', now: T0 })
    assert.equal(errorFor(noPhone, 'phone-code'), MESSAGES.code)
    assert.equal(noPhone.pending, null)
  })

  test('a wrong email code empties only the email box', () => {
    const state = fail(signingUp(), apiError(400, WRONG_CODE, { code: 'wrong_email_code' }))
    assert.equal(state.step, SIGNUP_CODES)
    assert.equal(state.emailCode, '')
    assert.equal(state.phoneCode, OTHER_SIX)
    assert.equal(errorFor(state, 'email-code'), WRONG_CODE)
    // typing the right one sends both again
    const again = run(state, { type: 'signup-code', channel: 'email', value: '111111' })
    assert.equal(again.pending.request.emailCode, '111111')
    assert.equal(again.pending.request.phoneCode, OTHER_SIX)
  })

  test('a wrong mobile code empties only the mobile box', () => {
    const state = fail(signingUp(), apiError(400, WRONG_CODE, { code: 'wrong_phone_code' }))
    assert.equal(state.phoneCode, '')
    assert.equal(state.emailCode, SIX)
    assert.equal(errorFor(state, 'phone-code'), WRONG_CODE)
    // typing in the other box does not clear it
    assert.equal(errorFor(run(state, { type: 'signup-code', channel: 'email', value: '1' }), 'phone-code'), WRONG_CODE)
  })

  test('terms_required goes back to the form with the box flagged, and the codes still go', () => {
    const message = 'Please agree to the terms and privacy policy to create your account.'
    const state = fail(signingUp(), apiError(400, message, { code: 'terms_required' }))
    assert.equal(state.step, SIGNUP)
    assert.equal(state.agreed, false)
    assert.equal(errorFor(state, 'terms'), message)
    // ticking it and pressing again makes the account with the same codes, no new ones
    const again = run(state, { type: 'agree', value: true }, { type: 'submit', now: T0 + 1000 })
    assert.equal(again.pending.kind, 'signup')
    assert.equal(again.pending.request.acceptTerms, true)
    assert.equal(again.pending.request.emailCode, SIX)
    assert.equal(again.pending.request.phoneCode, OTHER_SIX)
  })

  test('an address taken meanwhile goes back to the form, by the right box', () => {
    const byPhone = fail(
      signingUp(),
      apiError(409, 'There’s already an account with this mobile number. Sign in instead.', { code: ACCOUNT_EXISTS }),
    )
    assert.equal(byPhone.step, SIGNUP)
    assert.equal(byPhone.error.field, 'phone')
    assert.equal(byPhone.error.identifier, '9876543210')
    const byEmail = fail(
      signingUp(),
      apiError(409, 'There’s already an account with this email. Sign in instead.', { code: ACCOUNT_EXISTS }),
    )
    assert.equal(byEmail.error.field, 'email')
    assert.equal(byEmail.error.identifier, 'asha@example.com')
  })

  test('a field the server refuses goes back to the form, by that field', () => {
    const state = fail(signingUp(), apiError(422, MESSAGES.password))
    assert.equal(state.step, SIGNUP)
    assert.equal(errorFor(state, 'password'), MESSAGES.password)
    const other = fail(signingUp(), apiError(422, 'Something odd.'))
    assert.equal(errorFor(other, null), 'Something odd.')
  })

  test('a network failure stays on the codes, keeping both', () => {
    const state = fail(signingUp(), apiError(0, 'offline'))
    assert.equal(state.step, SIGNUP_CODES)
    assert.equal(state.emailCode, SIX)
    assert.equal(errorFor(state, null), 'offline')
  })

  test('the account made signs in', () => {
    const state = signIn(signingUp(), { public_id: 'p2', name: 'Asha Rao', is_new: true })
    assert.equal(state.step, DONE)
    assert.equal(state.user.is_new, true)
    assert.equal(state.password, '')
  })

  test('each code has its own resend, after its own countdown', () => {
    const state = onCodesStep()
    assert.equal(run(state, { type: 'resend', channel: 'phone', now: T0 + 30_000 }), state)
    const resending = run(state, { type: 'resend', channel: 'phone', now: T0 + 60_000 })
    assert.equal(resending.pending.kind, 'signup-resend')
    assert.deepEqual(resending.pending.request, {
      call: 'send',
      channel: 'phone',
      destination: '+919876543210',
      purpose: 'sign_up',
    })
  })

  test('a resent code empties its own box only, and restarts its own countdown', () => {
    const typed = run(
      onCodesStep(),
      { type: 'signup-code', channel: 'email', value: SIX },
      { type: 'signup-code', channel: 'phone', value: '12' },
    )
    const resending = run(typed, { type: 'resend', channel: 'phone', now: T0 + 60_000 })
    const state = answer(resending, { type: 'sent', resendAfter: 90, now: T0 + 60_000 })
    assert.equal(state.phoneCode, '')
    assert.equal(state.emailCode, SIX)
    assert.equal(state.notice, MESSAGES.resentPhone)
    assert.equal(signupResendLeft(state, 'phone', T0 + 60_000), 90)
    assert.equal(signupResendLeft(state, 'email', T0 + 60_000), 0)
  })

  test('change goes back to the form; the same details go straight back to the codes', () => {
    const typed = run(onCodesStep(), { type: 'signup-code', channel: 'email', value: SIX })
    const back = run(typed, { type: 'change' })
    assert.equal(back.step, SIGNUP)
    const again = run(back, { type: 'submit', now: T0 + 1000 })
    assert.equal(again.step, SIGNUP_CODES)
    assert.equal(again.pending, null)
    assert.equal(again.emailCode, SIX)
  })

  test('a changed email gets a new code; the mobile code still stands', () => {
    const typed = run(
      onCodesStep(),
      { type: 'signup-code', channel: 'email', value: SIX },
      { type: 'signup-code', channel: 'phone', value: '12' },
    )
    const changed = run(typed, { type: 'change' }, { type: 'email', value: 'ravi@example.com' }, { type: 'submit', now: T0 })
    assert.deepEqual(changed.pending.request.sends, [{ channel: 'email', destination: 'ravi@example.com' }])
    assert.equal(changed.emailCode, '')
    assert.equal(changed.phoneCode, '12')
  })
})

describe('a forgotten password', () => {
  test('something that is neither an email nor a mobile is caught by its box', () => {
    const state = run(forgotTyped('asha'), { type: 'submit', now: T0 })
    assert.equal(state.pending, null)
    assert.equal(errorFor(state, 'identifier'), MESSAGES.identifier)
  })

  test('asks for a reset code to the email or mobile', () => {
    assert.deepEqual(run(forgotTyped(), { type: 'submit', now: T0 }).pending.request, {
      call: 'send',
      channel: 'email',
      destination: 'asha@example.com',
      purpose: 'reset_password',
    })
    assert.deepEqual(run(forgotTyped('98765 43210'), { type: 'submit', now: T0 }).pending.request, {
      call: 'send',
      channel: 'phone',
      destination: '+919876543210',
      purpose: 'reset_password',
    })
  })

  test('once sent, the code and the new password are asked for', () => {
    const state = onResetStep()
    assert.equal(state.step, RESET)
    assert.deepEqual(state.sentTo, { channel: 'email', destination: 'asha@example.com' })
    assert.equal(resendLeft(state, T0), 60)
    assert.equal(state.password, '')
  })

  test('the last digit of the code does not send it: the password is still to come', () => {
    const state = run(onResetStep(), { type: 'code', value: SIX })
    assert.equal(state.code, SIX)
    assert.equal(state.pending, null)
  })

  test('a short code, then a short password, are each caught by their box', () => {
    const noCode = run(onResetStep(), { type: 'password', value: 'long enough' }, { type: 'submit', now: T0 })
    assert.equal(errorFor(noCode, 'code'), MESSAGES.code)
    const shortPassword = run(onResetStep(), { type: 'code', value: SIX }, { type: 'password', value: 'short' }, { type: 'submit', now: T0 })
    assert.equal(errorFor(shortPassword, 'password'), MESSAGES.password)
    assert.equal(shortPassword.pending, null)
  })

  test('the code and the new password go together, and sign in', () => {
    const saving = run(onResetStep(), { type: 'code', value: SIX }, { type: 'password', value: 'new password' }, { type: 'submit', now: T0 })
    assert.deepEqual(saving.pending.request, {
      call: 'reset',
      channel: 'email',
      destination: 'asha@example.com',
      code: SIX,
      password: 'new password',
    })
    const done = signIn(saving)
    assert.equal(done.step, DONE)
    assert.equal(done.password, '')
  })

  test('a wrong code empties the code box and keeps the password', () => {
    const saving = run(onResetStep(), { type: 'code', value: SIX }, { type: 'password', value: 'new password' }, { type: 'submit', now: T0 })
    const state = fail(saving, apiError(400, WRONG_CODE))
    assert.equal(state.step, RESET)
    assert.equal(state.code, '')
    assert.equal(state.password, 'new password')
    assert.equal(errorFor(state, 'code'), WRONG_CODE)
  })

  test('a password the server refuses is shown by the password box', () => {
    const saving = run(onResetStep(), { type: 'code', value: SIX }, { type: 'password', value: 'new password' }, { type: 'submit', now: T0 })
    assert.equal(errorFor(fail(saving, apiError(422, MESSAGES.password)), 'password'), MESSAGES.password)
    assert.equal(errorFor(fail(saving, apiError(403, 'This account can’t sign in')), null), 'This account can’t sign in')
  })

  test('resend asks for another reset code after the countdown', () => {
    const state = onResetStep()
    assert.equal(run(state, { type: 'resend', now: T0 + 10_000 }), state)
    assert.equal(run(state, { type: 'resend', now: T0 + 60_000 }).pending.request.purpose, 'reset_password')
  })

  test('change goes back to the email or mobile, and sending there again goes back to the code', () => {
    const back = run(onResetStep(), { type: 'password', value: 'abc' }, { type: 'change' })
    assert.equal(back.step, FORGOT)
    assert.equal(back.password, '')
    assert.equal(back.identifier, 'asha@example.com')
    const again = run(back, { type: 'submit', now: T0 + 5000 })
    assert.equal(again.step, RESET)
    assert.equal(again.notice, MESSAGES.alreadySent)
  })

  test('an email the server cannot use is shown by the box', () => {
    const state = fail(run(forgotTyped('asha@example.c'), { type: 'submit', now: T0 }), apiError(422, MESSAGES.email))
    assert.equal(errorFor(state, 'identifier'), MESSAGES.email)
  })
})

describe('Google', () => {
  test('a credential is sent without the terms first', () => {
    const state = run(initialState(), { type: 'google', credential: 'jwt' })
    assert.deepEqual(state.pending.request, { call: 'google', credential: 'jwt', acceptTerms: false })
  })

  test('an empty credential does nothing, and Google only starts from signing in', () => {
    const state = initialState()
    assert.equal(run(state, { type: 'google', credential: '' }), state)
    const code = codeMode()
    assert.equal(run(code, { type: 'google', credential: 'jwt' }), code)
  })

  test('a new Google account asks for the terms, then sends the same credential again', () => {
    const asking = run(initialState(), { type: 'google', credential: 'jwt' })
    const terms = fail(asking, apiError(400, 'agree', { code: 'terms_required' }))
    assert.equal(terms.step, TERMS)
    assert.equal(terms.via, 'google')
    const unticked = run(terms, { type: 'accept' })
    assert.equal(errorFor(unticked, 'terms'), MESSAGES.terms)
    const retry = run(terms, { type: 'agree', value: true }, { type: 'submit', now: T0 })
    assert.deepEqual(retry.pending.request, { call: 'google', credential: 'jwt', acceptTerms: true })
    const done = signIn(retry)
    assert.equal(done.step, DONE)
    assert.equal(done.credential, null)
  })

  test('back from the terms forgets the credential', () => {
    const asking = run(initialState(), { type: 'google', credential: 'jwt' })
    const back = run(fail(asking, apiError(400, 'agree', { code: 'terms_required' })), { type: 'change' })
    assert.equal(back.step, PASSWORD)
    assert.equal(back.credential, null)
  })

  test('a Google refusal goes back to the start, by the Google button', () => {
    const asking = run(initialState(), { type: 'google', credential: 'jwt' })
    const conflict = apiError(409, 'This email is already on an account. Sign in with a code sent to it instead.')
    const state = fail(asking, conflict)
    assert.equal(state.step, PASSWORD)
    assert.equal(state.credential, null)
    assert.equal(errorFor(state, 'google'), conflict.message)
  })

  test('a refusal after the terms also goes back to the start', () => {
    const asking = run(initialState(), { type: 'google', credential: 'jwt' })
    const terms = fail(asking, apiError(400, 'agree', { code: 'terms_required' }))
    const retry = run(terms, { type: 'agree', value: true }, { type: 'accept' })
    const state = fail(retry, apiError(401, 'Google could not confirm that account.'))
    assert.equal(state.step, PASSWORD)
    assert.equal(errorFor(state, 'google'), 'Google could not confirm that account.')
  })

  test('a terms_required after agreeing does not loop back to the terms', () => {
    const asking = run(initialState(), { type: 'google', credential: 'jwt' })
    const terms = fail(asking, apiError(400, 'agree', { code: 'terms_required' }))
    const accepting = run(terms, { type: 'agree', value: true }, { type: 'accept' })
    const state = fail(accepting, apiError(400, 'offline', { code: 'terms_required' }))
    assert.equal(state.step, PASSWORD)
    assert.equal(errorFor(state, 'google'), 'offline')
  })
})

describe('errors', () => {
  test('a server message is shown as it came', () => {
    assert.deepEqual(readProblem(apiError(503, 'We couldn’t send the code just now.')), {
      status: 503,
      message: 'We couldn’t send the code just now.',
      code: null,
      retryAfter: null,
    })
  })

  test('anything that is not from the server gets a plain sentence', () => {
    assert.equal(readProblem(new TypeError('x is not a function')).message, MESSAGES.unknown)
    assert.equal(readProblem(undefined).message, MESSAGES.unknown)
  })

  test('an unusable email from the server is shown by the field', () => {
    const state = fail(run(emailTyped('asha@example.c'), { type: 'send', now: T0 }), apiError(422, MESSAGES.email))
    assert.equal(errorFor(state, 'destination'), MESSAGES.email)
  })

  test('a refused account is a general error on the step it happened', () => {
    const state = fail(run(onCodeStep(), { type: 'code', value: SIX }), apiError(403, 'This account can’t sign in'))
    assert.equal(state.step, CODE)
    assert.equal(errorFor(state, null), 'This account can’t sign in')
  })

  test('unknown events leave the state alone', () => {
    const state = initialState()
    assert.equal(reduce(state, { type: 'nonsense' }), state)
  })
})

describe('counting down', () => {
  test('seconds round up, and never go below zero', () => {
    const wait = { until: T0 + 1500 }
    assert.equal(secondsLeft(wait, T0), 2)
    assert.equal(secondsLeft(wait, T0 + 1499), 1)
    assert.equal(secondsLeft(wait, T0 + 9999), 0)
    assert.equal(secondsLeft(null, T0), 0)
  })

  test('the wait reads short', () => {
    assert.equal(formatWait(42), '42s')
    assert.equal(formatWait(0), '0s')
    assert.equal(formatWait(60), '1:00')
    assert.equal(formatWait(245), '4:05')
    assert.equal(formatWait(900), '15 min')
  })

  test('a screen reader hears the wait once, then when it is over', () => {
    const wait = { key: waitKey('email', 'a@b.co'), until: T0 + 60_000, seconds: 60 }
    const first = waitAnnouncement(wait, T0)
    assert.equal(first, 'You can ask for another code in 1 minute.')
    assert.equal(waitAnnouncement(wait, T0 + 30_000), first)
    assert.equal(waitAnnouncement(wait, T0 + 60_000), 'You can ask for another code now.')
    assert.equal(waitAnnouncement({ ...wait, seconds: 45 }, T0), 'You can ask for another code in 45 seconds.')
    assert.equal(waitAnnouncement(wait, T0, 'mobile code'), 'You can ask for another mobile code in 1 minute.')
    assert.equal(waitAnnouncement(null, T0), '')
  })

  test('the clock runs until the last wait is over', () => {
    assert.equal(clockUntil(initialState()), null)
    const state = onCodesStep()
    assert.equal(clockUntil(state), T0 + 60_000)
    const later = answer(run(state, { type: 'resend', channel: 'email', now: T0 + 60_000 }), {
      type: 'sent',
      resendAfter: 90,
      now: T0 + 60_000,
    })
    assert.equal(clockUntil(later), T0 + 150_000)
  })
})

describe('safeNext', () => {
  test('a path on this site is kept', () => {
    assert.equal(safeNext('/account'), '/account')
    assert.equal(safeNext('/account/addresses?new=1#form'), '/account/addresses?new=1#form')
    assert.equal(safeNext('/peace-lily'), '/peace-lily')
  })

  test('anything that leaves the site is refused', () => {
    for (const next of [
      'https://evil.example',
      '//evil.example',
      '/\\evil.example',
      '/\t/evil.example',
      '/\n/evil.example',
      'javascript:alert(1)',
      'account',
      ' /account',
      '',
      null,
      undefined,
      42,
      `/${'a'.repeat(3000)}`,
    ]) {
      assert.equal(safeNext(next), null, JSON.stringify(next))
    }
  })

  test('/login itself is refused, so signing in cannot loop', () => {
    assert.equal(safeNext('/login'), null)
    assert.equal(safeNext('/login?next=/account'), null)
    assert.equal(safeNext('/loginless-plant'), '/loginless-plant')
  })
})

describe('opening /login on a way in', () => {
  test('?mode= picks the way in, and anything else signs in with a password', () => {
    for (const [value, mode] of [
      ['signup', 'sign-up'],
      [' SignUp ', 'sign-up'],
      ['code', 'code'],
      ['forgot', 'forgot'],
      ['sign-up', 'sign-in'],
      ['magic', 'sign-in'],
      ['constructor', 'sign-in'],
      ['__proto__', 'sign-in'],
      ['', 'sign-in'],
      [null, 'sign-in'],
      [undefined, 'sign-in'],
    ]) {
      assert.equal(modeFromUrl(value), mode, JSON.stringify(value))
    }
  })

  test('the flow starts on the first step of its mode', () => {
    assert.equal(initialState().step, PASSWORD)
    assert.equal(initialState(modeFromUrl('signup')).step, SIGNUP)
    assert.equal(initialState(modeFromUrl('code')).step, CHOOSE)
    assert.equal(initialState(modeFromUrl('forgot')).step, FORGOT)
    assert.equal(initialState(modeFromUrl('nonsense')).step, PASSWORD)
    assert.equal(initialState('toString').step, PASSWORD)
  })

  test('opened on sign-up, it is the same as switching to it', () => {
    const opened = initialState('sign-up')
    assert.deepEqual(opened, run(initialState(), { type: 'mode', to: 'sign-up' }))
    // And the other ways in are still a switch away.
    assert.equal(run(opened, { type: 'mode', to: 'sign-in' }).step, PASSWORD)
  })
})

describe('what the code steps say about an address with no account', () => {
  test('an email is told a link to make one was sent; a phone is not', () => {
    assert.equal(
      noAccountNote({ channel: 'email', destination: 'nobody@example.com' }),
      'No account? We’ve emailed you a link to create one.',
    )
    assert.equal(noAccountNote({ channel: 'phone', destination: '+919876543210' }), '')
    assert.equal(noAccountNote(null), '')
  })

  test('after a sign-in code or a reset code to an email', () => {
    const code = answer(run(emailTyped(), { type: 'send', now: T0 }), { type: 'sent', resendAfter: 60 })
    assert.equal(code.step, CODE)
    assert.match(noAccountNote(code.sentTo), /No account\?/)

    const forgot = run(initialState('forgot'), { type: 'identifier', value: 'asha@example.com' }, { type: 'send', now: T0 })
    const reset = answer(forgot, { type: 'sent', resendAfter: 60 })
    assert.equal(reset.step, RESET)
    assert.match(noAccountNote(reset.sentTo), /No account\?/)
  })
})


describe('the ways in offered (methods.js)', () => {
  const GOOGLE_ONLY = ['google']
  const URL_WORDS = ['', 'signup', 'code', 'forgot', 'nonsense', 'toString']

  test('for now the shop offers Google alone', () => {
    assert.deepEqual(SIGN_IN_METHODS, GOOGLE_ONLY)
    assert.deepEqual(ALL_SIGN_IN_METHODS, ['google', 'password', 'code'])
  })

  test('with Google alone, the flow and every ?mode= open on the Google screen', () => {
    assert.equal(initialState(undefined, GOOGLE_ONLY).step, WITH_GOOGLE)
    for (const word of URL_WORDS) {
      assert.equal(initialState(modeFromUrl(word), GOOGLE_ONLY).step, WITH_GOOGLE, word)
    }
    for (const mode of ['sign-in', 'code', 'sign-up', 'forgot']) {
      assert.equal(initialState(mode, GOOGLE_ONLY).step, WITH_GOOGLE, mode)
      assert.equal(modeAllowed(mode, GOOGLE_ONLY), false, mode)
    }
  })

  test('with Google alone, no other way in can be switched to or used', () => {
    const start = initialState('sign-in', GOOGLE_ONLY)
    for (const to of ['sign-in', 'code', 'sign-up', 'forgot']) {
      assert.equal(run(start, { type: 'mode', to }), start, to)
    }
    for (const event of [
      { type: 'submit', now: T0 },
      { type: 'login', now: T0 },
      { type: 'send', now: T0 },
      { type: 'create', now: T0 },
      { type: 'verify' },
      { type: 'reset' },
    ]) {
      assert.equal(run(start, event), start, event.type)
    }
  })

  test('with Google alone, a new account agrees to the terms, and back or a refusal returns to Google', () => {
    const asking = run(initialState('sign-up', GOOGLE_ONLY), { type: 'google', credential: 'jwt' })
    assert.deepEqual(asking.pending.request, { call: 'google', credential: 'jwt', acceptTerms: false })

    const terms = fail(asking, apiError(400, 'agree', { code: 'terms_required' }))
    assert.equal(terms.step, TERMS)
    assert.equal(run(terms, { type: 'change' }).step, WITH_GOOGLE)

    const retry = run(terms, { type: 'agree', value: true }, { type: 'submit', now: T0 })
    assert.deepEqual(retry.pending.request, { call: 'google', credential: 'jwt', acceptTerms: true })
    assert.equal(signIn(retry).step, DONE)

    const refused = fail(asking, apiError(503, 'Google sign-in isn’t set up.'))
    assert.equal(refused.step, WITH_GOOGLE)
    assert.equal(errorFor(refused, 'google'), 'Google sign-in isn’t set up.')
  })

  test('with every way in, the flow is exactly as it was', () => {
    assert.deepEqual(initialState(undefined, ALL_SIGN_IN_METHODS), initialState())
    assert.equal(initialState(undefined, ALL_SIGN_IN_METHODS).step, PASSWORD)
    const expected = { '': PASSWORD, signup: SIGNUP, code: CHOOSE, forgot: FORGOT, nonsense: PASSWORD, toString: PASSWORD }
    for (const word of URL_WORDS) {
      assert.equal(initialState(modeFromUrl(word), ALL_SIGN_IN_METHODS).step, expected[word], word)
    }
    for (const mode of ['sign-in', 'code', 'sign-up', 'forgot']) assert.equal(modeAllowed(mode), true, mode)
    const start = initialState()
    assert.equal(run(start, { type: 'mode', to: 'code' }).step, CHOOSE)
    assert.equal(run(start, { type: 'mode', to: 'sign-up' }).step, SIGNUP)
    assert.equal(run(start, { type: 'mode', to: 'forgot' }).step, FORGOT)
    assert.equal(run(start, { type: 'google', credential: 'jwt' }).pending.kind, 'google')
  })

  test('a code alone beside Google brings back only the code', () => {
    const methods = ['google', 'code']
    assert.equal(initialState('sign-in', methods).step, WITH_GOOGLE)
    assert.equal(initialState('code', methods).step, CHOOSE)
    assert.equal(initialState('sign-up', methods).step, WITH_GOOGLE)
    assert.equal(run(initialState(undefined, methods), { type: 'mode', to: 'code' }).step, CHOOSE)
  })
})
