import { useId, useRef } from 'react'
import { CODE_LENGTH, errorFor, formatWait, sendLeft } from './flow.js'
import { Heading, Message, SwitchLink, describedBy } from './parts.jsx'
import { useStepFocus } from './useStepFocus.js'

/** A forgotten password, first step: the email or mobile to send a reset code to. */
export default function ForgotStep({ state, now, actions, titleId, headingLevel, focusOnMount }) {
  const fieldId = useId()
  const errorId = useId()
  const hintId = useId()
  const fieldRef = useRef(null)

  useStepFocus({ focusOnMount, first: fieldRef, error: state.error, fields: { identifier: fieldRef } })

  const busy = Boolean(state.pending)
  const sending = state.pending?.kind === 'send'
  const left = sendLeft(state, now)
  const fieldError = errorFor(state, 'identifier')

  const submit = (event) => {
    event.preventDefault()
    actions.submit()
  }

  return (
    <form className="signin-form" noValidate onSubmit={submit} aria-busy={busy || undefined}>
      <Heading level={headingLevel} id={titleId}>
        Reset your password
      </Heading>
      <p className="signin-lede" id={hintId}>
        {`Enter the email or mobile number on your account. If there’s an account with it, we’ll send a ${CODE_LENGTH}-digit code to choose a new password.`}
      </p>

      <div className="signin-field">
        <label className="signin-label" htmlFor={fieldId}>
          Email or mobile number
        </label>
        <input
          ref={fieldRef}
          id={fieldId}
          className="signin-input"
          type="text"
          inputMode="email"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          maxLength={254}
          readOnly={busy}
          value={state.identifier}
          onChange={(event) => actions.setIdentifier(event.target.value)}
          aria-invalid={fieldError ? true : undefined}
          aria-describedby={describedBy(errorId, hintId)}
        />
        <Message id={errorId}>{fieldError}</Message>
      </div>

      <button type="submit" className="signin-primary" aria-disabled={busy || left > 0 || undefined}>
        {sending ? 'Sending…' : left > 0 ? `Send code (${formatWait(left)})` : 'Send code'}
      </button>
      <Message>{errorFor(state, null)}</Message>

      <div className="signin-switch">
        <SwitchLink onClick={() => actions.mode('sign-in')}>Back to sign in</SwitchLink>
      </div>
    </form>
  )
}
