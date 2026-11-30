/**
 * The sign-in flow, wired to the server.
 *
 * flow.js decides everything: what step comes next, and what request (if any)
 * the state now wants made. This hook makes that request when one appears,
 * reports the answer back as an event, and keeps a clock ticking while there is
 * a wait to count down. Nothing here decides anything.
 */
import { useEffect, useMemo, useReducer, useRef, useState } from 'react'
import { sendSignInCode, signInWithGoogle, verifySignInCode } from '../accountApi.js'
import { DONE, initialState, reduce } from './flow.js'

function call(request) {
  switch (request.call) {
    case 'send':
      return sendSignInCode(request.channel, request.destination)
    case 'verify':
      return verifySignInCode(request)
    case 'google':
      return signInWithGoogle(request.credential, { acceptTerms: request.acceptTerms })
    default:
      return Promise.reject(new Error(`unknown request ${request.call}`))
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
 * `onSignedIn(user)` is called once, when the flow reaches its end.
 * Returns the state, the current time (for countdowns), and the actions.
 */
export function useSignInFlow({ onSignedIn } = {}) {
  const [state, dispatch] = useReducer(reduce, undefined, initialState)
  const now = useClock(state.wait?.until ?? null)

  // Each request is made exactly once, even if React runs this effect twice.
  const started = useRef(new Set())
  useEffect(() => {
    const job = state.pending
    if (!job || started.current.has(job.id)) return
    started.current.add(job.id)
    call(job.request).then(
      (answer) =>
        job.request.call === 'send'
          ? dispatch({ type: 'sent', id: job.id, resendAfter: answer?.resend_after, now: Date.now() })
          : dispatch({ type: 'signed-in', id: job.id, user: answer?.user ?? null }),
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
      chooseChannel: (channel) => dispatch({ type: 'channel', channel }),
      setEmail: (value) => dispatch({ type: 'email', value }),
      setPhone: (value) => dispatch({ type: 'phone', value }),
      send: () => dispatch({ type: 'send', now: Date.now() }),
      setCode: (value) => dispatch({ type: 'code', value }),
      verify: () => dispatch({ type: 'verify' }),
      resend: () => dispatch({ type: 'resend', now: Date.now() }),
      change: () => dispatch({ type: 'change' }),
      google: (credential) => dispatch({ type: 'google', credential }),
      setName: (value) => dispatch({ type: 'name', value }),
      setAgreed: (value) => dispatch({ type: 'agree', value }),
      accept: () => dispatch({ type: 'accept' }),
    }),
    [],
  )

  return { state, now, actions }
}
