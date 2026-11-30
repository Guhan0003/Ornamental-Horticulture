import { useId, useRef } from 'react'
import PhoneField from '../ui/PhoneField.jsx'
import { CODE_LENGTH, errorFor, formatWait, modeAllowed, sendLeft } from './flow.js'
import { Heading, Message, SwitchLink, describedBy } from './parts.jsx'
import { useStepFocus } from './useStepFocus.js'

/**
 * Signing in with a code: an email or phone to send one to. The code only signs
 * in to an account that is already there; it never makes one.
 */
export default function ChooseStep({ state, now, actions, titleId, headingLevel, focusOnMount }) {
  const fieldId = useId()
  const errorId = useId()
  const hintId = useId()
  const radios = useId()
  const fieldRef = useRef(null)

  useStepFocus({ focusOnMount, first: fieldRef, error: state.error, fields: { destination: fieldRef } })

  const busy = Boolean(state.pending)
  const sending = state.pending?.kind === 'send'
  const left = sendLeft(state, now)
  const fieldError = errorFor(state, 'destination')
  const isEmail = state.channel === 'email'

  const submit = (event) => {
    event.preventDefault()
    actions.submit()
  }

  return (
    <form className="signin-form" noValidate onSubmit={submit} aria-busy={busy || undefined}>
      <Heading level={headingLevel} id={titleId}>
        Sign in with a code
      </Heading>
      <p className="signin-lede">We’ll send a one-time code to the email or mobile on your account.</p>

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
            aria-describedby={describedBy(errorId, hintId)}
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
            aria-describedby={describedBy(errorId, hintId)}
          />
        )}
        <Message id={errorId}>{fieldError}</Message>
      </div>

      {/* aria-disabled rather than disabled: a disabled button drops the focus
          out of the sheet, and the flow ignores a second press anyway. */}
      <button type="submit" className="signin-primary" aria-disabled={busy || left > 0 || undefined}>
        {sending ? 'Sending…' : left > 0 ? `Send code (${formatWait(left)})` : 'Send code'}
      </button>
      <p className="signin-hint" id={hintId}>
        {isEmail
          ? `We’ll email you a ${CODE_LENGTH}-digit code.`
          : `We’ll send a ${CODE_LENGTH}-digit code on WhatsApp.`}
      </p>

      <Message>{errorFor(state, null)}</Message>

      <div className="signin-switch">
        {modeAllowed('sign-in', state.methods) && (
          <SwitchLink onClick={() => actions.mode('sign-in')}>Sign in with a password instead</SwitchLink>
        )}
        {modeAllowed('sign-up', state.methods) && (
          <p>
            New here? <SwitchLink onClick={() => actions.mode('sign-up')}>Create an account</SwitchLink>
          </p>
        )}
      </div>
    </form>
  )
}
