// Run with `npm test`.
import assert from 'node:assert/strict'
import { describe, test } from 'node:test'
import {
  CHOOSE,
  CODE,
  CODE_LENGTH,
  DONE,
  MESSAGES,
  TERMS,
  checkDestination,
  describeDestination,
  destinationFor,
  errorFor,
  formatWait,
  initialState,
  readProblem,
  reduce,
  resendLeft,
  safeNext,
  secondsLeft,
  sendLeft,
  waitAnnouncement,
  waitKey,
} from './flow.js'

const T0 = 1_700_000_000_000

/** Run events through the reducer, in order. */
const run = (state, ...events) => events.reduce(reduce, state)

/** A server error shaped like ApiError. */
const apiError = (status, message, extra = {}) => Object.assign(new Error(message), { status, ...extra })

const emailTyped = (email = 'asha@example.com') => run(initialState(), { type: 'email', value: email })

/** Email typed, code asked for and sent: on the code step with a 60-second wait. */
function onCodeStep(email = 'asha@example.com') {
  const asked = run(emailTyped(email), { type: 'send', now: T0 })
  return run(asked, { type: 'sent', id: asked.pending.id, resendAfter: 60, now: T0 })
}

const SIX = '123456'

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
})

describe('choosing and sending', () => {
  test('starts on the choose step with email selected', () => {
    const state = initialState()
    assert.equal(state.step, CHOOSE)
    assert.equal(state.channel, 'email')
    assert.equal(state.pending, null)
  })

  test('the channel toggles between email and phone, and nothing else', () => {
    assert.equal(run(initialState(), { type: 'channel', channel: 'phone' }).channel, 'phone')
    assert.equal(run(initialState(), { type: 'channel', channel: 'fax' }).channel, 'email')
  })

  test('send with a bad email shows the error by the field, and asks nothing', () => {
    const state = run(initialState(), { type: 'email', value: 'nope' }, { type: 'send', now: T0 })
    assert.equal(state.pending, null)
    assert.equal(errorFor(state, 'destination'), MESSAGES.email)
  })

  test('typing again clears a field error', () => {
    const state = run(
      initialState(),
      { type: 'email', value: 'nope' },
      { type: 'send', now: T0 },
      { type: 'email', value: 'nope@' },
    )
    assert.equal(state.error, null)
  })

  test('send asks the server for a code to the typed destination', () => {
    const state = run(emailTyped(' Asha@Example.com '), { type: 'send', now: T0 })
    assert.deepEqual(state.pending.request, { call: 'send', channel: 'email', destination: 'Asha@Example.com' })
    assert.equal(state.pending.kind, 'send')
  })

  test('a phone is sent as +91 and ten digits', () => {
    const state = run(
      initialState(),
      { type: 'channel', channel: 'phone' },
      { type: 'phone', value: '9876543210' },
      { type: 'send', now: T0 },
    )
    assert.deepEqual(state.pending.request, { call: 'send', channel: 'phone', destination: '+919876543210' })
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
})

describe('the code', () => {
  test('only digits are kept, up to the length', () => {
    const state = run(onCodeStep(), { type: 'code', value: '12 3-4' })
    assert.equal(state.code, '1234')
    assert.equal(state.pending, null)
  })

  test('the last digit submits it', () => {
    const state = run(onCodeStep(), { type: 'code', value: SIX })
    assert.equal(state.code.length, CODE_LENGTH)
    assert.deepEqual(state.pending.request, {
      call: 'verify',
      channel: 'email',
      destination: 'asha@example.com',
      code: SIX,
      acceptTerms: false,
      name: '',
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
    const checking = run(onCodeStep(), { type: 'code', value: SIX })
    const wrong = apiError(400, "That code isn't right, or it has expired. Ask for a new one.")
    const state = run(checking, { type: 'failed', id: checking.pending.id, error: wrong, now: T0 })
    assert.equal(state.step, CODE)
    assert.equal(state.code, '')
    assert.equal(errorFor(state, 'code'), wrong.message)
    // and typing again clears it
    assert.equal(run(state, { type: 'code', value: '1' }).error, null)
  })

  test('the right code signs in', () => {
    const checking = run(onCodeStep(), { type: 'code', value: SIX })
    const user = { public_id: 'p1', name: 'Asha' }
    const state = run(checking, { type: 'signed-in', id: checking.pending.id, user })
    assert.equal(state.step, DONE)
    assert.equal(state.user, user)
    assert.equal(state.pending, null)
  })

  test('a network failure keeps the code and shows a general error', () => {
    const checking = run(onCodeStep(), { type: 'code', value: SIX })
    const offline = apiError(0, 'Could not reach the server. Check your connection and try again.')
    const state = run(checking, { type: 'failed', id: checking.pending.id, error: offline, now: T0 })
    assert.equal(state.step, CODE)
    assert.equal(state.code, SIX)
    assert.equal(errorFor(state, null), offline.message)
    // verify can be pressed again
    assert.equal(run(state, { type: 'verify' }).pending.kind, 'verify')
  })
})

describe('resending', () => {
  test('resend is refused until the countdown ends', () => {
    const state = onCodeStep()
    assert.equal(run(state, { type: 'resend', now: T0 + 30_000 }), state)
    const resending = run(state, { type: 'resend', now: T0 + 60_000 })
    assert.equal(resending.pending.kind, 'resend')
    assert.deepEqual(resending.pending.request, { call: 'send', channel: 'email', destination: 'asha@example.com' })
  })

  test('a resent code restarts the countdown and says so', () => {
    const resending = run(onCodeStep(), { type: 'code', value: '12' }, { type: 'resend', now: T0 + 61_000 })
    const state = run(resending, { type: 'sent', id: resending.pending.id, resendAfter: 60, now: T0 + 61_000 })
    assert.equal(state.step, CODE)
    assert.equal(state.code, '')
    assert.equal(state.notice, MESSAGES.resent)
    assert.equal(resendLeft(state, T0 + 61_000), 60)
  })

  test('a 429 counts down from Retry-After', () => {
    const resending = run(onCodeStep(), { type: 'resend', now: T0 + 60_000 })
    const tooMany = apiError(429, 'Too many codes asked for. Try again in 15 minutes.', { retryAfter: 900 })
    const state = run(resending, { type: 'failed', id: resending.pending.id, error: tooMany, now: T0 + 60_000 })
    assert.equal(state.step, CODE)
    assert.equal(errorFor(state, null), tooMany.message)
    assert.equal(resendLeft(state, T0 + 60_000), 900)
  })

  test('a 429 on the first send disables send for that destination only', () => {
    const asked = run(emailTyped(), { type: 'send', now: T0 })
    const tooMany = apiError(429, 'Too many codes asked for. Try again in 1 minute.', { retryAfter: 42 })
    const state = run(asked, { type: 'failed', id: asked.pending.id, error: tooMany, now: T0 })
    assert.equal(state.step, CHOOSE)
    assert.equal(sendLeft(state, T0), 42)
    // pressing send again does nothing until then
    assert.equal(run(state, { type: 'send', now: T0 + 1000 }), state)
    // another address is not held up
    const other = run(state, { type: 'email', value: 'ravi@example.com' })
    assert.equal(sendLeft(other, T0), 0)
    // and after the wait it goes through
    assert.equal(run(state, { type: 'send', now: T0 + 42_000 }).pending.kind, 'send')
  })

  test('a 429 without Retry-After shows the message and does not invent a wait', () => {
    const asked = run(emailTyped(), { type: 'send', now: T0 })
    const tooMany = apiError(429, 'Too many codes asked for.')
    const state = run(asked, { type: 'failed', id: asked.pending.id, error: tooMany, now: T0 })
    assert.equal(sendLeft(state, T0), 0)
    assert.equal(errorFor(state, null), tooMany.message)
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
    const second = run(first, { type: 'change' }, { type: 'email', value: 'ravi@example.com' }, { type: 'send', now: T0 })
    assert.notEqual(second.pending.id, oldId)
    assert.equal(run(second, { type: 'sent', id: oldId, resendAfter: 60, now: T0 }), second)
  })
})

describe('a new account and the terms', () => {
  const termsRequired = () =>
    apiError(400, 'Please agree to the terms and privacy policy to create your account.', { code: 'terms_required' })

  function onTermsStep() {
    const checking = run(onCodeStep(), { type: 'code', value: SIX })
    return run(checking, { type: 'failed', id: checking.pending.id, error: termsRequired(), now: T0 })
  }

  test('terms_required from verify opens the terms step, keeping the code', () => {
    const state = onTermsStep()
    assert.equal(state.step, TERMS)
    assert.equal(state.via, 'code')
    assert.equal(state.code, SIX)
    assert.equal(state.error, null)
  })

  test('accepting without the box ticked says so, by the box', () => {
    const state = run(onTermsStep(), { type: 'accept' })
    assert.equal(state.pending, null)
    assert.equal(errorFor(state, 'terms'), MESSAGES.terms)
    assert.equal(run(state, { type: 'agree', value: true }).error, null)
  })

  test('accepting retries the same code with the terms agreed and the name', () => {
    const state = run(onTermsStep(), { type: 'name', value: '  Asha Rao ' }, { type: 'agree', value: true }, { type: 'accept' })
    assert.deepEqual(state.pending.request, {
      call: 'verify',
      channel: 'email',
      destination: 'asha@example.com',
      code: SIX,
      acceptTerms: true,
      name: 'Asha Rao',
    })
  })

  test('the name is cut to what the server takes', () => {
    const state = run(onTermsStep(), { type: 'name', value: 'a'.repeat(200) })
    assert.equal(state.name.length, 120)
  })

  test('a code that expired meanwhile goes back to the code box; the agreement stands', () => {
    const accepting = run(onTermsStep(), { type: 'agree', value: true }, { type: 'accept' })
    const expired = apiError(400, "That code isn't right, or it has expired. Ask for a new one.")
    const state = run(accepting, { type: 'failed', id: accepting.pending.id, error: expired, now: T0 })
    assert.equal(state.step, CODE)
    assert.equal(state.code, '')
    assert.equal(errorFor(state, 'code'), expired.message)
    // the next code goes in with the terms already agreed
    assert.equal(run(state, { type: 'code', value: '654321' }).pending.request.acceptTerms, true)
  })

  test('a network failure on accept stays on the terms step', () => {
    const accepting = run(onTermsStep(), { type: 'agree', value: true }, { type: 'accept' })
    const state = run(accepting, { type: 'failed', id: accepting.pending.id, error: apiError(0, 'offline'), now: T0 })
    assert.equal(state.step, TERMS)
    assert.equal(errorFor(state, null), 'offline')
  })

  test('accepting signs in', () => {
    const accepting = run(onTermsStep(), { type: 'agree', value: true }, { type: 'accept' })
    const state = run(accepting, { type: 'signed-in', id: accepting.pending.id, user: { name: 'Asha', is_new: true } })
    assert.equal(state.step, DONE)
  })
})

describe('Google', () => {
  test('a credential is sent without the terms first', () => {
    const state = run(initialState(), { type: 'google', credential: 'jwt' })
    assert.deepEqual(state.pending.request, { call: 'google', credential: 'jwt', acceptTerms: false })
  })

  test('an empty credential does nothing', () => {
    const state = initialState()
    assert.equal(run(state, { type: 'google', credential: '' }), state)
  })

  test('a new Google account asks for the terms, then sends the same credential again', () => {
    const asking = run(initialState(), { type: 'google', credential: 'jwt' })
    const terms = run(asking, {
      type: 'failed',
      id: asking.pending.id,
      error: apiError(400, 'agree', { code: 'terms_required' }),
      now: T0,
    })
    assert.equal(terms.step, TERMS)
    assert.equal(terms.via, 'google')
    const retry = run(terms, { type: 'agree', value: true }, { type: 'accept' })
    assert.deepEqual(retry.pending.request, { call: 'google', credential: 'jwt', acceptTerms: true })
    const done = run(retry, { type: 'signed-in', id: retry.pending.id, user: { name: 'Asha' } })
    assert.equal(done.step, DONE)
    assert.equal(done.credential, null)
  })

  test('a Google refusal goes back to the start, by the Google button', () => {
    const asking = run(initialState(), { type: 'google', credential: 'jwt' })
    const conflict = apiError(409, 'This email is already on an account. Sign in with a code sent to it instead.')
    const state = run(asking, { type: 'failed', id: asking.pending.id, error: conflict, now: T0 })
    assert.equal(state.step, CHOOSE)
    assert.equal(state.credential, null)
    assert.equal(errorFor(state, 'google'), conflict.message)
  })

  test('a refusal after the terms also goes back to the start', () => {
    const asking = run(initialState(), { type: 'google', credential: 'jwt' })
    const terms = run(asking, {
      type: 'failed',
      id: asking.pending.id,
      error: apiError(400, 'agree', { code: 'terms_required' }),
      now: T0,
    })
    const retry = run(terms, { type: 'agree', value: true }, { type: 'accept' })
    const expired = apiError(401, 'Google could not confirm that account.')
    const state = run(retry, { type: 'failed', id: retry.pending.id, error: expired, now: T0 })
    assert.equal(state.step, CHOOSE)
    assert.equal(errorFor(state, 'google'), expired.message)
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
    const asked = run(emailTyped('asha@example.c'), { type: 'send', now: T0 })
    const state = run(asked, {
      type: 'failed',
      id: asked.pending.id,
      error: apiError(422, 'Enter a valid email address.'),
      now: T0,
    })
    assert.equal(errorFor(state, 'destination'), 'Enter a valid email address.')
  })

  test('a refused account is a general error on the step it happened', () => {
    const checking = run(onCodeStep(), { type: 'code', value: SIX })
    const state = run(checking, {
      type: 'failed',
      id: checking.pending.id,
      error: apiError(403, "This account can't sign in"),
      now: T0,
    })
    assert.equal(state.step, CODE)
    assert.equal(errorFor(state, null), "This account can't sign in")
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
    // the same sentence all the way through, so it is not repeated every second
    assert.equal(waitAnnouncement(wait, T0 + 30_000), first)
    assert.equal(waitAnnouncement(wait, T0 + 60_000), 'You can ask for another code now.')
    assert.equal(waitAnnouncement({ ...wait, seconds: 45 }, T0), 'You can ask for another code in 45 seconds.')
    assert.equal(waitAnnouncement(null, T0), '')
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
