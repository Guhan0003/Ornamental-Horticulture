import { formatWait, resendWait, secondsLeft, waitAnnouncement } from './flow.js'

/**
 * "Nothing yet? Resend code", counting down to when the server will take
 * another request. The button's own count changes every second; a hidden line
 * says it once, and again when it is over.
 *
 * By default it is for the one code on the step (`state.sentTo`). The sign-up
 * codes pass their own `wait`, `resending`, and `what` ("email code").
 */
export function ResendLine({
  state,
  now,
  onResend,
  isEmail,
  wait = resendWait(state),
  resending = state.pending?.kind === 'resend',
  what = 'code',
  prompt,
}) {
  const busy = Boolean(state.pending)
  const left = secondsLeft(wait, now)
  const words = prompt ?? (isEmail ? 'Nothing yet? Check your spam folder, or' : 'Nothing yet? Check WhatsApp, or')

  return (
    <div className="signin-resend">
      <span>{words}</span>
      <button type="button" className="signin-link" aria-disabled={busy || left > 0 || undefined} onClick={onResend}>
        {resending ? 'Sending…' : left > 0 ? `Resend ${what} in ${formatWait(left)}` : `Resend ${what}`}
      </button>
      <span className="visually-hidden" aria-live="polite">
        {waitAnnouncement(wait, now, what)}
      </span>
    </div>
  )
}
