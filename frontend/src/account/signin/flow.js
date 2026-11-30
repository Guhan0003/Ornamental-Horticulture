/**
 * The sign-in flow as plain data: which step the customer is on, what they have
 * typed, what is being asked of the server, and what to show when it answers.
 *
 * Kept apart from the components so every path through it (a wrong code, a new
 * account that must agree to the terms, a code asked for again too soon) can be
 * tested with `node --test`, without a browser. The components only draw the state
 * and send events; useSignInFlow.js runs whatever request the state asks for and
 * reports back with another event.
 *
 * The steps:
 *
 *   choose ──send──▶ code ──verify──▶ done
 *     │  ▲            │  ▲
 *     │  └──change────┘  │ a wrong code comes back here
 *     │                  │
 *     └──google──▶ terms ┘ (a new account must agree first; the same code, or
 *                           the same Google credential, is then tried again)
 *
 * A request in flight is `pending`, numbered from `seq`. An answer carries that
 * number, and one that no longer matches (the customer pressed "change" while it
 * was on its way) is ignored, so a late reply can never drag them back a step.
 */
import { isIndianMobile } from '../ui/phoneDigits.js'

/** Digits in a code. The server's OTP_LENGTH defaults to the same. */
export const CODE_LENGTH = 6

export const CHOOSE = 'choose'
export const CODE = 'code'
export const TERMS = 'terms'
export const DONE = 'done'

export const TERMS_REQUIRED = 'terms_required'

export const MESSAGES = {
  // The same sentences the server uses, so the customer reads one voice.
  email: 'Enter a valid email address.',
  phone: 'Enter a 10-digit Indian mobile number.',
  code: `Enter the ${CODE_LENGTH}-digit code.`,
  terms: 'Please tick the box to agree to the Terms and the Privacy Policy.',
  unknown: 'Something went wrong. Please try again.',
  resent: 'We sent a new code.',
  alreadySent: 'We already sent a code there a moment ago. Enter it below.',
}

// Syntax only, like the server: whether the address takes mail is what the code finds out.
const EMAIL_SHAPE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

/** A fresh flow, as the sheet or the page first shows it. */
export function initialState() {
  return {
    step: CHOOSE,
    channel: 'email',
    email: '',
    phone: '',
    // Where the code went: `{channel, destination}`, once one has.
    sentTo: null,
    code: '',
    name: '',
    agreed: false,
    // What the terms step retries: 'code' or 'google'.
    via: null,
    // Google's ID token, kept only until the terms are agreed and it is sent again.
    credential: null,
    seq: 0,
    // `{id, kind, request}` while the server is being asked something.
    pending: null,
    // `{message, field}`: field is 'destination', 'code', 'terms', 'google' or null.
    error: null,
    // A quiet status line that is not an error ("We sent a new code.").
    notice: '',
    // `{key, until, seconds, sent}`: when another code may be asked for, and for where.
    wait: null,
    user: null,
  }
}

/* ---------------- destinations ---------------- */

/** What the server is sent for the chosen channel: a trimmed email, or +91 and ten digits. */
export function destinationFor(channel, { email = '', phone = '' }) {
  return channel === 'phone' ? `+91${phone}` : email.trim()
}

/** The sentence to show if what was typed can't be right, or null. */
export function checkDestination(channel, { email = '', phone = '' }) {
  if (channel === 'phone') return isIndianMobile(phone) ? null : MESSAGES.phone
  return EMAIL_SHAPE.test(email.trim()) ? null : MESSAGES.email
}

/** "+91 98765 43210" for a phone, the address itself for an email. */
export function describeDestination(sentTo) {
  if (!sentTo) return ''
  const match = /^\+91(\d{5})(\d{5})$/.exec(sentTo.destination)
  return sentTo.channel === 'phone' && match ? `+91 ${match[1]} ${match[2]}` : sentTo.destination
}

/* ---------------- waiting before another code ---------------- */

/** Which destination a wait belongs to. Emails are compared as the server stores them. */
export const waitKey = (channel, destination) => `${channel}:${String(destination).trim().toLowerCase()}`

/** Whole seconds until `wait` is over, rounded up so the count never shows 0 too early. */
export function secondsLeft(wait, now) {
  if (!wait) return 0
  return Math.max(0, Math.ceil((wait.until - now) / 1000))
}

function waitingFor(state, channel, destination, now) {
  if (!state.wait || state.wait.key !== waitKey(channel, destination)) return 0
  return secondsLeft(state.wait, now)
}

/** Seconds before "Resend code" works again, for the code that was just sent. */
export function resendLeft(state, now) {
  if (!state.sentTo) return 0
  return waitingFor(state, state.sentTo.channel, state.sentTo.destination, now)
}

/**
 * Seconds before "Send code" works again for what is typed now. Only after a
 * refusal: when the wait follows a code that did go out, pressing "Send code"
 * simply goes back to that code instead.
 */
export function sendLeft(state, now) {
  if (state.wait?.sent) return 0
  return waitingFor(state, state.channel, destinationFor(state.channel, state), now)
}

/** "42s", "4:05", or "12 min" for the long waits the hourly limits bring. */
export function formatWait(seconds) {
  const s = Math.max(0, Math.ceil(seconds))
  if (s < 60) return `${s}s`
  if (s < 600) return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
  return `${Math.ceil(s / 60)} min`
}

function spokenDuration(seconds) {
  if (seconds < 60) return `${seconds} second${seconds === 1 ? '' : 's'}`
  const minutes = Math.ceil(seconds / 60)
  return `${minutes} minute${minutes === 1 ? '' : 's'}`
}

/**
 * What a screen reader hears about the wait. It does not change every second
 * (that would talk over everything else): one sentence when the wait starts,
 * and one when it is over.
 */
export function waitAnnouncement(wait, now) {
  if (!wait) return ''
  return secondsLeft(wait, now) > 0
    ? `You can ask for another code in ${spokenDuration(wait.seconds)}.`
    : 'You can ask for another code now.'
}

/* ---------------- where to go afterwards ---------------- */

/**
 * `next` if it is a path on this site, otherwise null.
 *
 * It arrives in the address bar, so anyone can write one into a link: only a
 * single leading slash is a path here. `//evil.example` and `/\evil.example` are
 * other sites to a browser, and browsers drop tabs and newlines from addresses,
 * so `/<tab>/evil.example` is one too. /login itself would only loop.
 */
export function safeNext(next) {
  if (typeof next !== 'string' || next.length === 0 || next.length > 2048) return null
  if (next[0] !== '/' || next[1] === '/') return null
  if (/[\\\u0000-\u001f\u007f]/.test(next)) return null
  if (/^\/login(?:[/?#]|$)/.test(next)) return null
  return next
}

/* ---------------- what the server said ---------------- */

/**
 * The parts of an error the flow acts on. Only an ApiError's message is fit to
 * show (it is a sentence the server wrote); anything else gets a plain one.
 */
export function readProblem(error) {
  const fromServer = typeof error?.status === 'number'
  const retryAfter = Number(error?.retryAfter)
  return {
    status: fromServer ? error.status : 0,
    message: fromServer && error.message ? String(error.message) : MESSAGES.unknown,
    code: error?.code ?? null,
    retryAfter: retryAfter > 0 ? Math.ceil(retryAfter) : null,
  }
}

/* ---------------- the transitions ---------------- */

function start(state, kind, request, extra = {}) {
  const id = state.seq + 1
  return { ...state, ...extra, seq: id, pending: { id, kind, request }, error: null, notice: '' }
}

const clearField = (error, field) => (error && (error.field === field || error.field === null) ? null : error)

function send(state, now) {
  if (state.step !== CHOOSE || state.pending) return state
  const problem = checkDestination(state.channel, state)
  if (problem) return { ...state, error: { message: problem, field: 'destination' }, notice: '' }

  const { channel } = state
  const destination = destinationFor(channel, state)
  if (waitingFor(state, channel, destination, now) > 0) {
    // A code went there moments ago and still works: go back to it rather than
    // ask for one the server would refuse.
    if (state.wait.sent) {
      return { ...state, step: CODE, sentTo: { channel, destination }, code: '', error: null, notice: MESSAGES.alreadySent }
    }
    return state
  }
  return start(state, 'send', { call: 'send', channel, destination })
}

function verify(state) {
  if (state.step !== CODE || state.pending || !state.sentTo) return state
  if (state.code.length !== CODE_LENGTH) return { ...state, error: { message: MESSAGES.code, field: 'code' } }
  // If they already agreed to the terms on an earlier try, that still stands.
  return start(state, 'verify', {
    call: 'verify',
    ...state.sentTo,
    code: state.code,
    acceptTerms: state.agreed,
    name: state.name.trim(),
  })
}

function typeCode(state, value) {
  if (state.step !== CODE || state.pending) return state
  const code = String(value ?? '').replace(/\D/g, '').slice(0, CODE_LENGTH)
  if (code === state.code) return state
  const next = { ...state, code, error: null, notice: '' }
  // The last digit sends it: no button to find on a phone keyboard.
  return code.length === CODE_LENGTH ? verify(next) : next
}

function resend(state, now) {
  if (state.step !== CODE || state.pending || !state.sentTo) return state
  if (resendLeft(state, now) > 0) return state
  return start(state, 'resend', { call: 'send', ...state.sentTo })
}

function change(state) {
  return {
    ...state,
    step: CHOOSE,
    sentTo: null,
    code: '',
    name: '',
    agreed: false,
    via: null,
    credential: null,
    pending: null,
    error: null,
    notice: '',
  }
}

function google(state, credential) {
  if (state.step !== CHOOSE || state.pending || !credential) return state
  return start(state, 'google', { call: 'google', credential, acceptTerms: false }, { credential })
}

function accept(state) {
  if (state.step !== TERMS || state.pending) return state
  if (!state.agreed) return { ...state, error: { message: MESSAGES.terms, field: 'terms' } }
  if (state.via === 'google') {
    return start(state, 'google', { call: 'google', credential: state.credential, acceptTerms: true })
  }
  return start(state, 'verify', {
    call: 'verify',
    ...state.sentTo,
    code: state.code,
    acceptTerms: true,
    name: state.name.trim(),
  })
}

function sent(state, { id, resendAfter, now }) {
  const job = state.pending
  if (!job || job.id !== id) return state
  const { channel, destination } = job.request
  const seconds = Math.max(0, Math.ceil(Number(resendAfter) || 0))
  const wait = seconds > 0 ? { key: waitKey(channel, destination), until: now + seconds * 1000, seconds, sent: true } : null
  const settled = { ...state, pending: null, wait, code: '', error: null, sentTo: { channel, destination } }
  return job.kind === 'resend' ? { ...settled, notice: MESSAGES.resent } : { ...settled, step: CODE, notice: '' }
}

function signedIn(state, { id, user }) {
  if (!state.pending || state.pending.id !== id) return state
  // The credential has done its job; nothing should hold on to it.
  return { ...state, step: DONE, user, pending: null, error: null, notice: '', credential: null }
}

function failed(state, { id, error, now }) {
  const job = state.pending
  if (!job || job.id !== id) return state
  const problem = readProblem(error)
  const settled = { ...state, pending: null }

  // A new account: ask for the terms, then try the same code or credential again.
  if (problem.code === TERMS_REQUIRED && state.step !== TERMS) {
    return { ...settled, step: TERMS, via: job.kind === 'google' ? 'google' : 'code', error: null, notice: '' }
  }

  // Too soon or too many: say so, and count down to when it may be tried again.
  if (problem.status === 429 && job.request.call === 'send') {
    const { channel, destination } = job.request
    const wait = problem.retryAfter
      ? {
          key: waitKey(channel, destination),
          until: now + problem.retryAfter * 1000,
          seconds: problem.retryAfter,
          // After a resend, the code already sent is still the one to type.
          sent: job.kind === 'resend',
        }
      : state.wait
    return { ...settled, wait, error: { message: problem.message, field: null } }
  }

  // Google said no, or its credential is too old to send again: back to the start.
  if (job.kind === 'google') {
    return {
      ...settled,
      step: CHOOSE,
      via: null,
      credential: null,
      error: { message: problem.message, field: 'google' },
    }
  }

  // A wrong or expired code, even from the terms step: an empty box to try again.
  if (job.kind === 'verify' && problem.status === 400) {
    return { ...settled, step: CODE, code: '', error: { message: problem.message, field: 'code' } }
  }

  if (job.kind === 'send' && problem.status === 422) {
    return { ...settled, error: { message: problem.message, field: 'destination' } }
  }

  return { ...settled, error: { message: problem.message, field: null } }
}

/**
 * The whole flow: `(state, event) => state`, for useReducer.
 *
 * Events from the customer: channel, email, phone, send, code, verify, resend,
 * change, google, name, agree, accept. Events from the server: sent, signed-in,
 * failed. Anything that needs the clock (send, resend, sent, failed) carries `now`.
 */
export function reduce(state, event) {
  switch (event.type) {
    case 'channel':
      if (state.step !== CHOOSE || state.pending) return state
      return { ...state, channel: event.channel === 'phone' ? 'phone' : 'email', error: null, notice: '' }
    case 'email':
      return { ...state, email: String(event.value ?? ''), error: clearField(state.error, 'destination') }
    case 'phone':
      return { ...state, phone: String(event.value ?? ''), error: clearField(state.error, 'destination') }
    case 'send':
      return send(state, event.now)
    case 'code':
      return typeCode(state, event.value)
    case 'verify':
      return verify(state)
    case 'resend':
      return resend(state, event.now)
    case 'change':
      return change(state)
    case 'google':
      return google(state, event.credential)
    case 'name':
      return { ...state, name: String(event.value ?? '').slice(0, 120) }
    case 'agree':
      return { ...state, agreed: Boolean(event.value), error: clearField(state.error, 'terms') }
    case 'accept':
      return accept(state)
    case 'sent':
      return sent(state, event)
    case 'signed-in':
      return signedIn(state, event)
    case 'failed':
      return failed(state, event)
    default:
      return state
  }
}

/** The error to show beside `field`, or null. */
export const errorFor = (state, field) => (state.error?.field === field ? state.error.message : null)
