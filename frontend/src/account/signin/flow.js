/**
 * The sign-in flow as plain data: which step the customer is on, what they have
 * typed, what is being asked of the server, and what to show when it answers.
 *
 * Kept apart from the components so every path through it (a wrong code, a
 * taken email, a code asked for again too soon) can be tested with `node --test`,
 * without a browser. The components only draw the state and send events;
 * useSignInFlow.js runs whatever request the state asks for and reports back
 * with another event.
 *
 * Four ways in, each a "mode" the customer can switch to from the others:
 *
 *   sign-in   password ──login──────────────────────────────▶ done
 *               └─google──▶ terms (a new Google account agrees first) ──▶ done
 *   code      choose ──send──▶ code ──verify──▶ done
 *   sign-up   signup ──send both codes──▶ signup-codes ──signup──▶ done
 *   forgot    forgot ──send──▶ reset ──reset──▶ done
 *
 * "change" steps back within a mode (code → choose, reset → forgot,
 * signup-codes → signup, terms → password). A code never makes an account: only
 * sign-up does, once both the email and the mobile have been proved.
 *
 * Which of these are offered is `methods` (methods.js). Without 'password' the
 * flow opens on one Google screen instead (with-google ──google──▶ terms ──▶
 * done), and a mode whose method is missing lands there too.
 *
 * A request in flight is `pending`, numbered from `seq`. An answer carries that
 * number, and one that no longer matches (the customer pressed "change" or
 * switched mode while it was on its way) is ignored, so a late reply can never
 * drag them back a step.
 */
import { cleanIndianMobile, isIndianMobile } from '../ui/phoneDigits.js'
import { ALL_SIGN_IN_METHODS } from './methods.js'

/** Digits in a code. The server's OTP_LENGTH defaults to the same. */
export const CODE_LENGTH = 6

/** The server's password rule: 8 characters at least, 72 bytes (bcrypt's limit) at most. */
export const PASSWORD_MIN = 8
export const PASSWORD_MAX_BYTES = 72
export const NAME_MAX = 120

export const WITH_GOOGLE = 'with-google'
export const PASSWORD = 'password'
export const CHOOSE = 'choose'
export const CODE = 'code'
export const SIGNUP = 'signup'
export const SIGNUP_CODES = 'signup-codes'
export const FORGOT = 'forgot'
export const RESET = 'reset'
export const TERMS = 'terms'
export const DONE = 'done'

/** What a 'mode' event can switch to, and the step each one starts on. */
export const MODES = { 'sign-in': PASSWORD, code: CHOOSE, 'sign-up': SIGNUP, forgot: FORGOT }

/** The methods (methods.js) each mode needs: making an account and resetting send codes too. */
const MODE_NEEDS = {
  'sign-in': ['password'],
  code: ['code'],
  'sign-up': ['password', 'code'],
  forgot: ['password', 'code'],
}

/** Whether `mode` can be switched to with these methods. */
export function modeAllowed(mode, methods = ALL_SIGN_IN_METHODS) {
  return Object.hasOwn(MODES, mode) && MODE_NEEDS[mode].every((method) => methods.includes(method))
}

/** Where a flow starts, and comes back to: signing in with a password, or the one Google screen. */
const homeStep = (methods) => (methods.includes('password') ? PASSWORD : WITH_GOOGLE)

/**
 * The /login page's `?mode=` words, and the mode each opens on. `signup` is in
 * the link the "no account with this email" email carries.
 */
const URL_MODES = { signup: 'sign-up', code: 'code', forgot: 'forgot' }

/** The mode for a `?mode=` value: one of the words above, otherwise signing in with a password. */
export function modeFromUrl(value) {
  const word = String(value ?? '').trim().toLowerCase()
  return Object.hasOwn(URL_MODES, word) ? URL_MODES[word] : 'sign-in'
}

/** The `purpose` a code is sent for, by the step that asks for it. */
const PURPOSE = {
  [CHOOSE]: 'sign_in',
  [CODE]: 'sign_in',
  [SIGNUP]: 'sign_up',
  [SIGNUP_CODES]: 'sign_up',
  [FORGOT]: 'reset_password',
  [RESET]: 'reset_password',
}

export const TERMS_REQUIRED = 'terms_required'
export const ACCOUNT_EXISTS = 'account_exists'
export const WRONG_EMAIL_CODE = 'wrong_email_code'
export const WRONG_PHONE_CODE = 'wrong_phone_code'

export const MESSAGES = {
  // The same sentences the server uses, so the customer reads one voice.
  email: 'Enter a valid email address.',
  phone: 'Enter a 10-digit Indian mobile number.',
  identifier: 'Enter your email or 10-digit mobile number.',
  name: 'Enter your name.',
  password: 'Use 8 to 72 characters for your password.',
  passwordMissing: 'Enter your password.',
  code: `Enter the ${CODE_LENGTH}-digit code.`,
  terms: 'Please tick the box to agree to the Terms and the Privacy Policy.',
  unknown: 'Something went wrong. Please try again.',
  resent: 'We sent a new code.',
  resentEmail: 'We sent a new code to your email.',
  resentPhone: 'We sent a new code on WhatsApp.',
  alreadySent: 'We already sent a code there a moment ago. Enter it below.',
}

// Syntax only, like the server: whether the address takes mail is what the code finds out.
const EMAIL_SHAPE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

/**
 * A fresh flow, as the sheet or the page first shows it: signing in with a
 * password, or the first step of `mode` (one of MODES) when the page's address
 * asks for another. `methods` are the ways in offered (methods.js); a mode they
 * do not cover opens on the home step, the Google screen when there is no
 * password sign-in.
 */
export function initialState(mode = 'sign-in', methods = ALL_SIGN_IN_METHODS) {
  return {
    step: modeAllowed(mode, methods) ? MODES[mode] : homeStep(methods),
    methods,
    // Sign in and forgot password: an email or a mobile number, as typed.
    identifier: '',
    // The password being typed: to sign in, for a new account, or a new one after a reset.
    password: '',
    // Sign in with a code, and sign up.
    channel: 'email',
    email: '',
    phone: '',
    name: '',
    agreed: false,
    // Where a sign-in or reset code went: `{channel, destination}`, once one has.
    sentTo: null,
    code: '',
    // Sign up: where each code went (null until it has), and what was typed for each.
    signupSentTo: { email: null, phone: null },
    emailCode: '',
    phoneCode: '',
    // What the terms step retries: only ever 'google' now.
    via: null,
    // Google's ID token, kept only until the terms are agreed and it is sent again.
    credential: null,
    seq: 0,
    // `{id, kind, request}` while the server is being asked something.
    pending: null,
    // `{message, field, code?, identifier?}`: field names the input it is about, or null.
    error: null,
    // A quiet status line that is not an error ("We sent a new code.").
    notice: '',
    // When another request may be made, by waitKey: `{until, seconds, sent}`.
    waits: {},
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

/**
 * What the code steps add after "If there's an account with …, we've sent it a
 * code": an email with no account is sent a link to make one instead, so it can
 * say so. A phone with none is sent nothing, so there is nothing to add.
 */
export function noAccountNote(sentTo) {
  return sentTo?.channel === 'email' ? 'No account? We’ve emailed you a link to create one.' : ''
}

/**
 * "Email or mobile number", read the way the server reads it: anything with an
 * @ is an email; otherwise ten digits of an Indian mobile, allowing spaces,
 * dashes, a leading 0 or +91. Returns `{channel, destination}` or null.
 */
export function parseIdentifier(text) {
  const value = String(text ?? '').trim()
  if (!value) return null
  if (value.includes('@')) return EMAIL_SHAPE.test(value) ? { channel: 'email', destination: value } : null
  if (/[^\d\s()+-]/.test(value)) return null
  let digits = value.replace(/\D/g, '')
  if (digits.length === 12 && digits.startsWith('91')) digits = digits.slice(2)
  else if (digits.length === 11 && digits.startsWith('0')) digits = digits.slice(1)
  return isIndianMobile(digits) ? { channel: 'phone', destination: `+91${digits}` } : null
}

/** What goes back into an "email or mobile" box for a destination: the email, or the ten digits. */
export function identifierText(channel, destination) {
  return channel === 'phone' ? String(destination ?? '').replace(/^\+91/, '') : String(destination ?? '')
}

/* ---------------- what is typed ---------------- */

/** The password rule: characters as a person counts them, bytes as bcrypt does. Null if fine. */
export function checkPassword(password) {
  const text = String(password ?? '')
  const characters = Array.from(text).length
  const bytes = new TextEncoder().encode(text).length
  return characters >= PASSWORD_MIN && bytes <= PASSWORD_MAX_BYTES ? null : MESSAGES.password
}

/** The first thing wrong with the sign-up form, as `{field, message}`, or null. */
export function checkSignUp({ name = '', email = '', phone = '', password = '', agreed = false }) {
  if (!name.trim()) return { field: 'name', message: MESSAGES.name }
  if (checkDestination('email', { email })) return { field: 'email', message: MESSAGES.email }
  if (checkDestination('phone', { phone })) return { field: 'phone', message: MESSAGES.phone }
  const weak = checkPassword(password)
  if (weak) return { field: 'password', message: weak }
  if (!agreed) return { field: 'terms', message: MESSAGES.terms }
  return null
}

const digitsOf = (value) => String(value ?? '').replace(/\D/g, '').slice(0, CODE_LENGTH)

/* ---------------- waiting before another request ---------------- */

/**
 * Which destination (and what for) a wait belongs to. Emails are compared as the
 * server stores them. A sign-in code and a reset code to the same address are
 * counted apart.
 */
export const waitKey = (channel, destination, purpose = 'sign_in') =>
  `${purpose}:${channel}:${String(destination).trim().toLowerCase()}`

const loginKey = (identifier) => waitKey('account', identifier, 'login')

/** Whole seconds until `wait` is over, rounded up so the count never shows 0 too early. */
export function secondsLeft(wait, now) {
  if (!wait) return 0
  return Math.max(0, Math.ceil((wait.until - now) / 1000))
}

function waitingFor(state, channel, destination, purpose, now) {
  return secondsLeft(state.waits[waitKey(channel, destination, purpose)], now)
}

function recordWait(waits, key, seconds, now, sent) {
  const whole = Math.max(0, Math.ceil(Number(seconds) || 0))
  const next = { ...waits }
  if (whole > 0) next[key] = { until: now + whole * 1000, seconds: whole, sent }
  else delete next[key]
  return next
}

/** The latest moment any wait ends, for the clock to tick until; null if there is none. */
export function clockUntil(state) {
  const ends = Object.values(state.waits).map((wait) => wait.until)
  return ends.length ? Math.max(...ends) : null
}

/** The wait on "Resend" for the code just sent (sign in or reset), or null. */
export function resendWait(state) {
  if (!state.sentTo || !PURPOSE[state.step]) return null
  return state.waits[waitKey(state.sentTo.channel, state.sentTo.destination, PURPOSE[state.step])] ?? null
}

/** Seconds before "Resend code" works again, for the code that was just sent. */
export function resendLeft(state, now) {
  return secondsLeft(resendWait(state), now)
}

/** The wait on one of the two sign-up codes, or null. */
export function signupWait(state, channel) {
  const destination = state.signupSentTo[channel]
  return destination ? (state.waits[waitKey(channel, destination, 'sign_up')] ?? null) : null
}

/** Seconds before the sign-up code to `channel` can be sent again. */
export const signupResendLeft = (state, channel, now) => secondsLeft(signupWait(state, channel), now)

/** The sign-up form's two destinations, as the server is sent them. */
const signupTargets = (state) => ({ email: destinationFor('email', state), phone: destinationFor('phone', state) })

/** Which sign-up codes still need sending: those not yet sent to what is typed now. */
function signupNeeds(state) {
  const targets = signupTargets(state)
  return ['email', 'phone'].filter((channel) => state.signupSentTo[channel] !== targets[channel])
}

/**
 * Seconds before the step's main button works again for what is typed now.
 *
 * For a code: only after a refusal. When the wait follows a code that did go
 * out, pressing "Send code" simply goes back to that code instead. For a
 * password: after too many tries.
 */
export function sendLeft(state, now) {
  switch (state.step) {
    case CHOOSE: {
      const wait = state.waits[waitKey(state.channel, destinationFor(state.channel, state), 'sign_in')]
      return wait?.sent ? 0 : secondsLeft(wait, now)
    }
    case FORGOT: {
      const parsed = parseIdentifier(state.identifier)
      const wait = parsed && state.waits[waitKey(parsed.channel, parsed.destination, 'reset_password')]
      return !wait || wait.sent ? 0 : secondsLeft(wait, now)
    }
    case SIGNUP: {
      const targets = signupTargets(state)
      return Math.max(0, ...signupNeeds(state).map((channel) => waitingFor(state, channel, targets[channel], 'sign_up', now)))
    }
    case PASSWORD: {
      const parsed = parseIdentifier(state.identifier)
      return parsed ? secondsLeft(state.waits[loginKey(parsed.destination)], now) : 0
    }
    default:
      return 0
  }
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
 * and one when it is over. `what` names the code when there are two.
 */
export function waitAnnouncement(wait, now, what = 'code') {
  if (!wait) return ''
  return secondsLeft(wait, now) > 0
    ? `You can ask for another ${what} in ${spokenDuration(wait.seconds)}.`
    : `You can ask for another ${what} now.`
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

/** The form field a server validation sentence is about, or null. */
function fieldForMessage(message) {
  switch (message.trim().replace(/\.?$/, '.')) {
    case MESSAGES.name:
      return 'name'
    case MESSAGES.password:
      return 'password'
    case MESSAGES.email:
      return 'email'
    case MESSAGES.phone:
      return 'phone'
    default:
      return null
  }
}

/** A taken email or mobile, with what "Sign in instead" should fill in. */
function accountExists(problem, channel, destination) {
  return {
    message: problem.message,
    field: channel,
    code: ACCOUNT_EXISTS,
    identifier: identifierText(channel, destination),
  }
}

/* ---------------- the transitions ---------------- */

const SIGNING_IN = new Set(['login', 'verify', 'signup', 'reset', 'google'])

/** Whether a request that may sign the customer in is on its way: that can't be walked away from. */
const signingIn = (state) => Boolean(state.pending && SIGNING_IN.has(state.pending.kind))

function start(state, kind, request, extra = {}) {
  const id = state.seq + 1
  return { ...state, ...extra, seq: id, pending: { id, kind, request }, error: null, notice: '' }
}

const problemAt = (state, field, message) => ({ ...state, error: { message, field }, notice: '' })

/** Typing clears an error about that field, or a general one; not one about another field. */
const clearField = (error, ...fields) => (error && (error.field === null || fields.includes(error.field)) ? null : error)

/** What the customer last typed as "who they are", from whichever step they are on. */
function carriedIdentifier(state) {
  switch (state.step) {
    case CHOOSE:
    case CODE:
      return state.channel === 'phone' ? state.phone : state.email
    case SIGNUP:
    case SIGNUP_CODES:
      return state.email || state.phone
    default:
      return state.identifier
  }
}

/** Put an email or mobile where the new step asks for one. */
function prefill(state, text) {
  if (!text) return state
  const kind = text.includes('@') ? 'email' : /\d/.test(text) ? 'phone' : null
  switch (state.step) {
    case PASSWORD:
    case FORGOT:
      return { ...state, identifier: text }
    case CHOOSE:
      if (kind === 'email') return { ...state, channel: 'email', email: text }
      if (kind === 'phone') return { ...state, channel: 'phone', phone: cleanIndianMobile(text) }
      return state
    case SIGNUP:
      if (kind === 'email') return { ...state, email: text }
      if (kind === 'phone') return { ...state, phone: cleanIndianMobile(text) }
      return state
    default:
      return state
  }
}

/**
 * Switch to another way in, carrying the email or mobile across. `identifier`
 * overrides what is carried (a taken address's "Sign in instead"). The password
 * never travels: one typed to sign in is not one to make an account with.
 */
function switchMode(state, to, identifier) {
  const step = modeAllowed(to, state.methods) ? MODES[to] : null
  if (!step || signingIn(state)) return state
  const carried = String(identifier ?? carriedIdentifier(state) ?? '').trim()
  const next = {
    ...state,
    step,
    pending: null,
    error: null,
    notice: '',
    sentTo: null,
    code: '',
    password: '',
    via: null,
    credential: null,
  }
  return prefill(next, carried)
}

/** Back one step within the mode. */
function change(state) {
  const back = { pending: null, error: null, notice: '' }
  switch (state.step) {
    case CODE:
      return { ...state, ...back, step: CHOOSE, sentTo: null, code: '' }
    case RESET:
      return { ...state, ...back, step: FORGOT, sentTo: null, code: '', password: '' }
    case SIGNUP_CODES:
      // The codes already sent still work if the details stay the same.
      return { ...state, ...back, step: SIGNUP }
    case TERMS:
      return { ...state, ...back, step: homeStep(state.methods), via: null, credential: null, agreed: false }
    default:
      return state
  }
}

/* sign in with a password */

function logIn(state, now) {
  if (state.step !== PASSWORD || state.pending) return state
  const parsed = parseIdentifier(state.identifier)
  if (!parsed) return problemAt(state, 'identifier', MESSAGES.identifier)
  if (!state.password) return problemAt(state, 'password', MESSAGES.passwordMissing)
  if (sendLeft(state, now) > 0) return state
  return start(state, 'login', { call: 'login', identifier: parsed.destination, password: state.password })
}

/* send a sign-in or reset code */

function sendCode(state, now) {
  if ((state.step !== CHOOSE && state.step !== FORGOT) || state.pending) return state
  let target
  if (state.step === CHOOSE) {
    const problem = checkDestination(state.channel, state)
    if (problem) return problemAt(state, 'destination', problem)
    target = { channel: state.channel, destination: destinationFor(state.channel, state) }
  } else {
    target = parseIdentifier(state.identifier)
    if (!target) return problemAt(state, 'identifier', MESSAGES.identifier)
  }

  const purpose = PURPOSE[state.step]
  const wait = state.waits[waitKey(target.channel, target.destination, purpose)]
  if (secondsLeft(wait, now) > 0) {
    // A code went there moments ago and still works: go back to it rather than
    // ask for one the server would refuse.
    if (wait.sent) {
      const step = state.step === CHOOSE ? CODE : RESET
      return { ...state, step, sentTo: target, code: '', error: null, notice: MESSAGES.alreadySent }
    }
    return state
  }
  return start(state, 'send', { call: 'send', ...target, purpose })
}

function resend(state, channel, now) {
  if (state.pending) return state
  if (state.step === SIGNUP_CODES) {
    const which = channel === 'phone' ? 'phone' : 'email'
    const destination = state.signupSentTo[which]
    if (!destination || signupResendLeft(state, which, now) > 0) return state
    return start(state, 'signup-resend', { call: 'send', channel: which, destination, purpose: 'sign_up' })
  }
  if ((state.step !== CODE && state.step !== RESET) || !state.sentTo) return state
  if (resendLeft(state, now) > 0) return state
  return start(state, 'resend', { call: 'send', ...state.sentTo, purpose: PURPOSE[state.step] })
}

/* the code: sign in, or reset */

function verify(state) {
  if (state.step !== CODE || state.pending || !state.sentTo) return state
  if (state.code.length !== CODE_LENGTH) return problemAt(state, 'code', MESSAGES.code)
  return start(state, 'verify', { call: 'verify', ...state.sentTo, code: state.code })
}

function typeCode(state, value) {
  if ((state.step !== CODE && state.step !== RESET) || state.pending) return state
  const code = digitsOf(value)
  if (code === state.code) return state
  const next = { ...state, code, error: clearField(state.error, 'code'), notice: '' }
  // Signing in, the last digit sends it: no button to find on a phone keyboard.
  // Resetting, the new password is still to come.
  return state.step === CODE && code.length === CODE_LENGTH ? verify(next) : next
}

function reset(state) {
  if (state.step !== RESET || state.pending || !state.sentTo) return state
  if (state.code.length !== CODE_LENGTH) return problemAt(state, 'code', MESSAGES.code)
  const weak = checkPassword(state.password)
  if (weak) return problemAt(state, 'password', weak)
  return start(state, 'reset', { call: 'reset', ...state.sentTo, code: state.code, password: state.password })
}

/* sign up */

function submitSignUp(state) {
  if (state.step !== SIGNUP_CODES || state.pending) return state
  if (state.emailCode.length !== CODE_LENGTH) return problemAt(state, 'email-code', MESSAGES.code)
  if (state.phoneCode.length !== CODE_LENGTH) return problemAt(state, 'phone-code', MESSAGES.code)
  return start(state, 'signup', {
    call: 'signup',
    name: state.name.trim(),
    email: state.signupSentTo.email,
    phone: state.signupSentTo.phone,
    password: state.password,
    emailCode: state.emailCode,
    phoneCode: state.phoneCode,
    acceptTerms: state.agreed,
  })
}

function createAccount(state, now) {
  if (state.step !== SIGNUP || state.pending) return state
  const problem = checkSignUp(state)
  if (problem) return problemAt(state, problem.field, problem.message)

  const needs = signupNeeds(state)
  if (needs.length === 0) {
    // Back from the codes, or from a refusal that left them usable: both still
    // stand for these details. With both typed, try again straight away.
    const codes = { ...state, step: SIGNUP_CODES, error: null, notice: '' }
    return codes.emailCode.length === CODE_LENGTH && codes.phoneCode.length === CODE_LENGTH
      ? submitSignUp(codes)
      : codes
  }
  if (sendLeft(state, now) > 0) return state

  const targets = signupTargets(state)
  const cleared = Object.fromEntries(needs.map((channel) => [`${channel}Code`, '']))
  return start(
    state,
    'signup-send',
    { call: 'send-signup', sends: needs.map((channel) => ({ channel, destination: targets[channel] })) },
    cleared,
  )
}

function typeSignupCode(state, channel, value) {
  if (state.step !== SIGNUP_CODES || state.pending) return state
  const which = channel === 'phone' ? 'phone' : 'email'
  const key = `${which}Code`
  const code = digitsOf(value)
  if (code === state[key]) return state
  const next = { ...state, [key]: code, error: clearField(state.error, `${which}-code`), notice: '' }
  // The last digit of the second code sends both.
  return next.emailCode.length === CODE_LENGTH && next.phoneCode.length === CODE_LENGTH ? submitSignUp(next) : next
}

/* Google, and its terms */

function google(state, credential) {
  if ((state.step !== PASSWORD && state.step !== WITH_GOOGLE) || state.pending || !credential) return state
  if (!state.methods.includes('google')) return state
  return start(state, 'google', { call: 'google', credential, acceptTerms: false }, { credential })
}

function accept(state) {
  if (state.step !== TERMS || state.pending) return state
  if (!state.agreed) return problemAt(state, 'terms', MESSAGES.terms)
  return start(state, 'google', { call: 'google', credential: state.credential, acceptTerms: true })
}

/** The step's main button, whichever step it is. */
function submit(state, now) {
  switch (state.step) {
    case PASSWORD:
      return logIn(state, now)
    case CHOOSE:
    case FORGOT:
      return sendCode(state, now)
    case CODE:
      return verify(state)
    case RESET:
      return reset(state)
    case SIGNUP:
      return createAccount(state, now)
    case SIGNUP_CODES:
      return submitSignUp(state)
    case TERMS:
      return accept(state)
    default:
      return state
  }
}

/* ---------------- answers ---------------- */

function sent(state, { id, resendAfter, now }) {
  const job = state.pending
  if (!job || job.id !== id) return state
  const { channel, destination, purpose } = job.request
  const waits = recordWait(state.waits, waitKey(channel, destination, purpose), resendAfter, now, true)
  const settled = { ...state, pending: null, waits, error: null }
  switch (job.kind) {
    case 'signup-resend':
      return {
        ...settled,
        [`${channel}Code`]: '',
        notice: channel === 'phone' ? MESSAGES.resentPhone : MESSAGES.resentEmail,
      }
    case 'resend':
      return { ...settled, code: '', notice: MESSAGES.resent }
    default:
      return {
        ...settled,
        step: state.step === FORGOT ? RESET : CODE,
        sentTo: { channel, destination },
        code: '',
        notice: '',
      }
  }
}

/**
 * Both sign-up codes asked for: `results` is one `{channel, resendAfter}` or
 * `{channel, error}` per code. Both out goes on to the codes; anything refused
 * stays on the form, with a taken address the refusal shown first. A code that
 * did go out is remembered, so pressing again sends only the other.
 */
function signupSent(state, { id, results = [], now }) {
  const job = state.pending
  if (!job || job.id !== id) return state
  let waits = state.waits
  const signupSentTo = { ...state.signupSentTo }
  const problems = []

  for (const result of results) {
    const destination = job.request.sends.find((item) => item.channel === result.channel)?.destination
    if (!destination) continue
    const key = waitKey(result.channel, destination, 'sign_up')
    if (!result.error) {
      waits = recordWait(waits, key, result.resendAfter, now, true)
      signupSentTo[result.channel] = destination
      continue
    }
    const problem = readProblem(result.error)
    if (problem.status === 429 && problem.retryAfter) waits = recordWait(waits, key, problem.retryAfter, now, false)
    if (problem.code === ACCOUNT_EXISTS) problems.unshift(accountExists(problem, result.channel, destination))
    else if (problem.status === 422) problems.push({ message: problem.message, field: result.channel })
    else problems.push({ message: problem.message, field: null })
  }

  const settled = { ...state, pending: null, waits, signupSentTo, notice: '' }
  if (problems.length) return { ...settled, step: SIGNUP, error: problems[0] }
  return { ...settled, step: SIGNUP_CODES, error: null }
}

function signedIn(state, { id, user }) {
  if (!state.pending || state.pending.id !== id) return state
  // The credential and the password have done their job; nothing should hold on to them.
  return { ...state, step: DONE, user, pending: null, error: null, notice: '', credential: null, password: '' }
}

function failed(state, { id, error, now }) {
  const job = state.pending
  if (!job || job.id !== id) return state
  const problem = readProblem(error)
  const settled = { ...state, pending: null }
  const general = { ...settled, error: { message: problem.message, field: null } }
  const at = (field, extra = {}) => ({ ...settled, ...extra, error: { message: problem.message, field } })

  switch (job.kind) {
    case 'google':
      // A new account: ask for the terms, then send the same credential again.
      if (problem.code === TERMS_REQUIRED && state.step !== TERMS) {
        return { ...settled, step: TERMS, via: 'google', error: null, notice: '' }
      }
      // Google said no, or its credential is too old to send again: back to the start.
      return at('google', { step: homeStep(state.methods), via: null, credential: null, agreed: false })

    case 'send':
    case 'resend':
    case 'signup-resend': {
      // Too soon or too many: say so, and count down to when it may be tried again.
      if (problem.status === 429) {
        const { channel, destination, purpose } = job.request
        const waits = problem.retryAfter
          ? // After a resend, the code already sent is still the one to type.
            recordWait(state.waits, waitKey(channel, destination, purpose), problem.retryAfter, now, job.kind !== 'send')
          : state.waits
        return { ...general, waits }
      }
      if (job.kind === 'send' && problem.status === 422) return at(state.step === FORGOT ? 'identifier' : 'destination')
      return general
    }

    case 'verify':
      // A wrong or expired code, or no account there: an empty box to try again.
      return problem.status === 400 ? at('code', { step: CODE, code: '' }) : general

    case 'reset':
      if (problem.status === 400) return at('code', { code: '' })
      if (problem.status === 422) return at(fieldForMessage(problem.message) === 'password' ? 'password' : null)
      return general

    case 'login': {
      // One answer for every mismatch, so the password box empties for another go.
      if (problem.status === 401) return at('password', { password: '' })
      if (problem.status === 429) {
        const waits = problem.retryAfter
          ? recordWait(state.waits, loginKey(job.request.identifier), problem.retryAfter, now, false)
          : state.waits
        return { ...general, waits }
      }
      return problem.status === 422 ? at('identifier') : general
    }

    case 'signup': {
      if (problem.code === WRONG_EMAIL_CODE) return at('email-code', { step: SIGNUP_CODES, emailCode: '' })
      if (problem.code === WRONG_PHONE_CODE) return at('phone-code', { step: SIGNUP_CODES, phoneCode: '' })
      // Checked before the codes are used, so they still work once the box is ticked.
      if (problem.code === TERMS_REQUIRED) return at('terms', { step: SIGNUP, agreed: false })
      if (problem.code === ACCOUNT_EXISTS) {
        // The server's sentence says which: "...with this mobile number..." or "...with this email...".
        const channel = /mobile|phone/i.test(problem.message) ? 'phone' : 'email'
        return { ...settled, step: SIGNUP, error: accountExists(problem, channel, state.signupSentTo[channel]) }
      }
      if (problem.status === 422) return at(fieldForMessage(problem.message), { step: SIGNUP })
      return general
    }

    default:
      return general
  }
}

/**
 * The whole flow: `(state, event) => state`, for useReducer.
 *
 * Events from the customer: mode, identifier, password, channel, email, phone,
 * name, agree, submit (the step's main button), send, login, verify, reset,
 * create, signup, accept, code, signup-code, resend, change, google. Events from
 * the server: sent, signup-sent, signed-in, failed. Anything that needs the
 * clock carries `now`.
 */
export function reduce(state, event) {
  switch (event.type) {
    case 'mode':
      return switchMode(state, event.to, event.identifier)
    case 'identifier':
      return { ...state, identifier: String(event.value ?? ''), error: clearField(state.error, 'identifier') }
    case 'password':
      return { ...state, password: String(event.value ?? ''), error: clearField(state.error, 'password') }
    case 'channel':
      if (state.step !== CHOOSE || state.pending) return state
      return { ...state, channel: event.channel === 'phone' ? 'phone' : 'email', error: null, notice: '' }
    case 'email':
      return { ...state, email: String(event.value ?? ''), error: clearField(state.error, 'destination', 'email') }
    case 'phone':
      return { ...state, phone: String(event.value ?? ''), error: clearField(state.error, 'destination', 'phone') }
    case 'name':
      return { ...state, name: String(event.value ?? '').slice(0, NAME_MAX), error: clearField(state.error, 'name') }
    case 'agree':
      return { ...state, agreed: Boolean(event.value), error: clearField(state.error, 'terms') }
    case 'submit':
      return submit(state, event.now)
    case 'send':
      return sendCode(state, event.now)
    case 'login':
      return logIn(state, event.now)
    case 'verify':
      return verify(state)
    case 'reset':
      return reset(state)
    case 'create':
      return createAccount(state, event.now)
    case 'signup':
      return submitSignUp(state)
    case 'accept':
      return accept(state)
    case 'code':
      return typeCode(state, event.value)
    case 'signup-code':
      return typeSignupCode(state, event.channel, event.value)
    case 'resend':
      return resend(state, event.channel, event.now)
    case 'change':
      return change(state)
    case 'google':
      return google(state, event.credential)
    case 'sent':
      return sent(state, event)
    case 'signup-sent':
      return signupSent(state, event)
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
