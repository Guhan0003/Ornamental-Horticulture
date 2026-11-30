/**
 * The sign-in flow, wired to the server.
 *
 * flow.js decides everything: what step comes next, and what request (if any)
 * the state now wants made. This hook makes that request when one appears,
 * reports the answer back as an event, and keeps a clock ticking while there is
 * a wait to count down. Nothing here decides anything.
 */
import { useEffect, useMemo, useReducer, useRef, useState } from 'react'
import { resetPassword, sendCode, signInWithGoogle, signInWithPassword, signUp, verifySignInCode } from '../accountApi.js'
import { DONE, clockUntil, initialState, reduce } from './flow.js'
import { SIGN_IN_METHODS } from './methods.js'

/**
 * Both sign-up codes at once. Each answer is kept, refused or not, so the flow
 * can tell which went out: `[{channel, resendAfter} | {channel, error}]`.
 */
const sendBoth = (sends) =>
  Promise.all(
    sends.map(({ channel, destination }) =>
      sendCode(channel, destination, 'sign_up').then(
        (answer) => ({ channel, resendAfter: answer?.resend_after }),
        (error) => ({ channel, error }),
      ),
    ),
  )

function call(request) {
  switch (request.call) {
    case 'send':
      return sendCode(request.channel, request.destination, request.purpose)
    case 'send-signup':
      return sendBoth(request.sends)
    case 'login':
      return signInWithPassword(request.identifier, request.password)
    case 'verify':
      return verifySignInCode(request)
    case 'signup':
      return signUp(request)
    case 'reset':
      return resetPassword(request)
    case 'google':
      return signInWithGoogle(request.credential, { acceptTerms: request.acceptTerms })
    default:
      return Promise.reject(new Error(`unknown request ${request.call}`))
  }
}

/** The event that reports a request's answer. */
function answered(job, answer) {
  switch (job.request.call) {
    case 'send':
      return { type: 'sent', id: job.id, resendAfter: answer?.resend_after, now: Date.now() }
    case 'send-signup':
      return { type: 'signup-sent', id: job.id, results: answer, now: Date.now() }
    default:
      return { type: 'signed-in', id: job.id, user: answer?.user ?? null }
  }
}

/** `Date.now()`, refreshed every second until `until` has passed. */
function useClock(until) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!until) return
    setNow(Date.now())
    const timer = setInterval(() => {
      const time = Date.now()
      setNow(time)
      if (time >= until) clearInterval(timer)
    }, 1000)
    return () => clearInterval(timer)
  }, [until])
  return now
}

/**
 * `onSignedIn(user)` is called once, when the flow reaches its end. `mode` is
 * the way in to start on (one of flow.js's MODES), read once, at the start, as
 * are `methods`, the ways in offered (methods.js).
 * Returns the state, the current time (for countdowns), and the actions.
 */
export function useSignInFlow({ onSignedIn, mode, methods = SIGN_IN_METHODS } = {}) {
  const [state, dispatch] = useReducer(reduce, mode, (first) => initialState(first, methods))
  const now = useClock(clockUntil(state))

  // Each request is made exactly once, even if React runs this effect twice.
  const started = useRef(new Set())
  useEffect(() => {
    const job = state.pending
    if (!job || started.current.has(job.id)) return
    started.current.add(job.id)
    call(job.request).then(
      (answer) => dispatch(answered(job, answer)),
      (error) => dispatch({ type: 'failed', id: job.id, error, now: Date.now() }),
    )
  }, [state.pending])

  // The latest callback, so the parent need not memoise it.
  const signedIn = useRef(onSignedIn)
  signedIn.current = onSignedIn
  useEffect(() => {
    if (state.step === DONE) signedIn.current?.(state.user)
  }, [state.step, state.user])

  const actions = useMemo(
    () => ({
      mode: (to, identifier) => dispatch({ type: 'mode', to, identifier }),
      setIdentifier: (value) => dispatch({ type: 'identifier', value }),
      setPassword: (value) => dispatch({ type: 'password', value }),
      chooseChannel: (channel) => dispatch({ type: 'channel', channel }),
      setEmail: (value) => dispatch({ type: 'email', value }),
      setPhone: (value) => dispatch({ type: 'phone', value }),
      setName: (value) => dispatch({ type: 'name', value }),
      setAgreed: (value) => dispatch({ type: 'agree', value }),
      submit: () => dispatch({ type: 'submit', now: Date.now() }),
      setCode: (value) => dispatch({ type: 'code', value }),
      setSignupCode: (channel, value) => dispatch({ type: 'signup-code', channel, value }),
      resend: (channel) => dispatch({ type: 'resend', channel, now: Date.now() }),
      change: () => dispatch({ type: 'change' }),
      google: (credential) => dispatch({ type: 'google', credential }),
    }),
    [],
  )

  return { state, now, actions }
}
