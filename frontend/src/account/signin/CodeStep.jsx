import { useEffect, useId, useRef } from 'react'
import CodeInput from '../ui/CodeInput.jsx'
import { CODE_LENGTH, describeDestination, errorFor, formatWait, resendLeft, waitAnnouncement } from './flow.js'
import { Heading, Message } from './parts.jsx'

/**
 * The second step: the code. It goes in by itself when the last digit is typed
 * (or the phone fills it in), and a wrong one empties the box with the reason
 * beside it. "Resend" counts down to when the server will take another request.
 */
export default function CodeStep({ state, now, actions, titleId, headingLevel }) {
  const codeId = useId()
  const sentId = useId()
  const errorId = useId()
  const codeRef = useRef(null)

  // Focus the box on arrival, and again after a wrong code empties it.
  const codeError = errorFor(state, 'code')
  useEffect(() => {
    codeRef.current?.focus()
  }, [codeError])

  const busy = Boolean(state.pending)
  const checking = state.pending?.kind === 'verify'
  const resending = state.pending?.kind === 'resend'
  const left = resendLeft(state, now)
  const isEmail = state.sentTo?.channel === 'email'

  const submit = (event) => {
    event.preventDefault()
    actions.verify()
  }

  return (
    <form className="signin-form" noValidate onSubmit={submit} aria-busy={busy || undefined}>
      <Heading level={headingLevel} id={titleId}>
        Enter your code
      </Heading>
      <p className="signin-lede" id={sentId}>
        We sent a code to <strong className="signin-destination">{describeDestination(state.sentTo)}</strong>.{' '}
        <button
          type="button"
          className="signin-link"
          onClick={actions.change}
          aria-label={isEmail ? 'Change the email address' : 'Change the phone number'}
        >
          Change
        </button>
      </p>

      <div className="signin-field">
        <label className="signin-label" htmlFor={codeId}>
          {CODE_LENGTH}-digit code
        </label>
        <CodeInput
          ref={codeRef}
          id={codeId}
          length={CODE_LENGTH}
          value={state.code}
          onChange={actions.setCode}
          invalid={Boolean(codeError)}
          readOnly={busy}
          aria-describedby={`${sentId} ${errorId}`}
        />
        <Message id={errorId}>{codeError}</Message>
      </div>

      <button type="submit" className="signin-primary" aria-disabled={busy || undefined}>
        {checking ? 'Checking…' : 'Continue'}
      </button>

      <div className="signin-resend">
        <span>{isEmail ? 'Nothing yet? Check your spam folder, or' : 'Nothing yet?'}</span>
        <button
          type="button"
          className="signin-link"
          aria-disabled={busy || left > 0 || undefined}
          onClick={actions.resend}
        >
          {resending ? 'Sending…' : left > 0 ? `Resend code in ${formatWait(left)}` : 'Resend code'}
        </button>
        {/* The button's own count changes every second; this says it once, and again when it is over. */}
        <span className="visually-hidden" aria-live="polite">
          {waitAnnouncement(state.wait, now)}
        </span>
      </div>

      <Message tone="notice">{state.notice}</Message>
      <Message>{errorFor(state, null)}</Message>
    </form>
  )
}
