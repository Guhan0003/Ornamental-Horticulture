import { useEffect, useId, useRef } from 'react'
import { describeDestination, errorFor } from './flow.js'
import { Heading, Message } from './parts.jsx'

/**
 * Only for a new account: the server will not make one until the customer has
 * agreed to the terms and the privacy policy, and it says so with
 * `terms_required`. The code they typed (or Google's credential) is still good,
 * so agreeing here finishes the sign-in without another code.
 */
export default function TermsStep({ state, actions, titleId, headingLevel }) {
  const nameId = useId()
  const agreeId = useId()
  const errorId = useId()
  const headingRef = useRef(null)

  // The heading, not the name field: it is what tells a screen reader why this step appeared.
  useEffect(() => {
    headingRef.current?.focus()
  }, [])

  const busy = Boolean(state.pending)
  const fromGoogle = state.via === 'google'
  const agreeError = errorFor(state, 'terms')

  const submit = (event) => {
    event.preventDefault()
    actions.accept()
  }

  return (
    <form className="signin-form" noValidate onSubmit={submit} aria-busy={busy || undefined}>
      <Heading ref={headingRef} level={headingLevel} id={titleId}>
        Create your account
      </Heading>
      <p className="signin-lede">
        {fromGoogle ? (
          'There’s no account for that Google address yet. One more step makes it.'
        ) : (
          <>
            There’s no account for <strong className="signin-destination">{describeDestination(state.sentTo)}</strong>{' '}
            yet. One more step makes it.
          </>
        )}
      </p>

      {/* Google already gave us their name. */}
      {!fromGoogle && (
        <div className="signin-field">
          <label className="signin-label" htmlFor={nameId}>
            Your name <span className="signin-optional">(optional)</span>
          </label>
          <input
            id={nameId}
            className="signin-input"
            type="text"
            autoComplete="name"
            maxLength={120}
            readOnly={busy}
            value={state.name}
            onChange={(event) => actions.setName(event.target.value)}
          />
        </div>
      )}

      <div className="signin-check">
        <input
          id={agreeId}
          type="checkbox"
          checked={state.agreed}
          onChange={(event) => actions.setAgreed(event.target.checked)}
          aria-invalid={agreeError ? true : undefined}
          aria-describedby={errorId}
          aria-required="true"
        />
        <label htmlFor={agreeId}>
          I agree to the{' '}
          <a href="/terms" target="_blank" rel="noopener noreferrer">
            Terms<span className="visually-hidden"> (opens in a new tab)</span>
          </a>{' '}
          and the{' '}
          <a href="/privacy" target="_blank" rel="noopener noreferrer">
            Privacy Policy<span className="visually-hidden"> (opens in a new tab)</span>
          </a>
        </label>
      </div>
      <Message id={errorId}>{agreeError}</Message>

      <button type="submit" className="signin-primary" aria-disabled={busy || undefined}>
        {busy ? 'Creating your account…' : 'Create my account'}
      </button>
      <button type="button" className="signin-link signin-back" onClick={actions.change}>
        {fromGoogle ? 'Back' : 'Use a different email or phone'}
      </button>

      <Message>{errorFor(state, null)}</Message>
    </form>
  )
}
