import { useEffect, useId, useRef } from 'react'
import PhoneField from '../ui/PhoneField.jsx'
import GoogleButton from './GoogleButton.jsx'
import { CODE_LENGTH, errorFor, formatWait, sendLeft } from './flow.js'
import { Heading, Message } from './parts.jsx'

/**
 * The first step: Continue with Google, or an email or phone to send a code to.
 * Signing in and signing up are the same steps, so it says so rather than
 * asking the customer to know which they are doing.
 */
export default function ChooseStep({ state, now, actions, titleId, headingLevel, reason, googleClientId, focusOnMount }) {
  const fieldId = useId()
  const errorId = useId()
  const radios = useId()
  const fieldRef = useRef(null)

  // Back here from "Change": straight to the field. Not on first opening, where
  // a keyboard springing up would cover half the sheet before it is read.
  useEffect(() => {
    if (focusOnMount) fieldRef.current?.focus()
  }, [focusOnMount])

  const busy = Boolean(state.pending)
  const sending = state.pending?.kind === 'send'
  const left = sendLeft(state, now)
  const fieldError = errorFor(state, 'destination')
  const isEmail = state.channel === 'email'

  const submit = (event) => {
    event.preventDefault()
    actions.send()
  }

  return (
    <form className="signin-form" noValidate onSubmit={submit} aria-busy={busy || undefined}>
      <Heading level={headingLevel} id={titleId}>
        Sign in
      </Heading>
      {reason ? (
        <p className="signin-reason">{reason}</p>
      ) : (
        <p className="signin-lede">To keep your addresses and follow your orders. New here? The same steps make your account.</p>
      )}

      {googleClientId && (
        <>
          <GoogleButton clientId={googleClientId} onCredential={actions.google} disabled={busy} />
          <Message tone="error">{errorFor(state, 'google')}</Message>
          <p className="signin-or">
            <span>or get a code</span>
          </p>
        </>
      )}

      <fieldset className="signin-segments" disabled={busy}>
        <legend className="visually-hidden">Send the code to my</legend>
        {[
          ['email', 'Email'],
          ['phone', 'Phone'],
        ].map(([value, label]) => (
          <label key={value} className="signin-segment">
            <input
              type="radio"
              name={radios}
              value={value}
              checked={state.channel === value}
              onChange={() => actions.chooseChannel(value)}
            />
            <span>{label}</span>
          </label>
        ))}
      </fieldset>

      <div className="signin-field">
        <label className="signin-label" htmlFor={fieldId}>
          {isEmail ? 'Email address' : 'Mobile number'}
        </label>
        {isEmail ? (
          <input
            ref={fieldRef}
            id={fieldId}
            className="signin-input"
            type="email"
            inputMode="email"
            autoComplete="email"
            autoCapitalize="none"
            spellCheck={false}
            maxLength={254}
            placeholder="you@example.com"
            readOnly={busy}
            value={state.email}
            onChange={(event) => actions.setEmail(event.target.value)}
            aria-invalid={fieldError ? true : undefined}
            aria-describedby={errorId}
          />
        ) : (
          <PhoneField
            ref={fieldRef}
            id={fieldId}
            placeholder="98765 43210"
            readOnly={busy}
            value={state.phone}
            onChange={actions.setPhone}
            invalid={Boolean(fieldError)}
            aria-describedby={errorId}
          />
        )}
        <Message id={errorId}>{fieldError}</Message>
      </div>

      {/* aria-disabled rather than disabled: a disabled button drops the focus
          out of the sheet, and the flow ignores a second press anyway. */}
      <button type="submit" className="signin-primary" aria-disabled={busy || left > 0 || undefined}>
        {sending ? 'Sending…' : left > 0 ? `Send code (${formatWait(left)})` : 'Send code'}
      </button>
      <p className="signin-hint">
        {isEmail
          ? `We’ll email you a ${CODE_LENGTH}-digit code. No password to remember.`
          : `We’ll send a ${CODE_LENGTH}-digit code on WhatsApp or by SMS.`}
      </p>

      <Message>{errorFor(state, null)}</Message>
    </form>
  )
}
