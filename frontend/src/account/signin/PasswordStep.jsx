import { useId, useRef } from 'react'
import GoogleButton from './GoogleButton.jsx'
import { errorFor, formatWait, modeAllowed, sendLeft } from './flow.js'
import { Heading, Message, PasswordField, SwitchLink, describedBy } from './parts.jsx'
import { useStepFocus } from './useStepFocus.js'

/**
 * The first step: Continue with Google, or an email or mobile number and the
 * password. From here the customer can sign in with a code instead, reset a
 * forgotten password, or make an account.
 */
export default function PasswordStep({ state, now, actions, titleId, headingLevel, reason, googleClientId, focusOnMount }) {
  const identifierId = useId()
  const identifierErrorId = useId()
  const passwordId = useId()
  const passwordErrorId = useId()
  const identifierRef = useRef(null)
  const passwordRef = useRef(null)

  useStepFocus({
    focusOnMount,
    first: identifierRef,
    error: state.error,
    fields: { identifier: identifierRef, password: passwordRef },
  })

  const busy = Boolean(state.pending)
  const signingIn = state.pending?.kind === 'login'
  const left = sendLeft(state, now)
  const identifierError = errorFor(state, 'identifier')
  const passwordError = errorFor(state, 'password')

  const submit = (event) => {
    event.preventDefault()
    actions.submit()
  }

  return (
    <form className="signin-form" noValidate onSubmit={submit} aria-busy={busy || undefined}>
      <Heading level={headingLevel} id={titleId}>
        Sign in
      </Heading>
      {reason ? (
        <p className="signin-reason">{reason}</p>
      ) : (
        <p className="signin-lede">To keep your addresses and follow your orders.</p>
      )}

      {googleClientId && state.methods.includes('google') && (
        <>
          <GoogleButton clientId={googleClientId} onCredential={actions.google} disabled={busy} />
          <Message tone="error">{errorFor(state, 'google')}</Message>
          <p className="signin-or">
            <span>or</span>
          </p>
        </>
      )}

      <div className="signin-field">
        <label className="signin-label" htmlFor={identifierId}>
          Email or mobile number
        </label>
        <input
          ref={identifierRef}
          id={identifierId}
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
          aria-invalid={identifierError ? true : undefined}
          aria-describedby={describedBy(identifierErrorId)}
        />
        <Message id={identifierErrorId}>{identifierError}</Message>
      </div>

      <div className="signin-field">
        <div className="signin-label-row">
          <label className="signin-label" htmlFor={passwordId}>
            Password
          </label>
          {modeAllowed('forgot', state.methods) && (
            <SwitchLink onClick={() => actions.mode('forgot')} disabled={busy}>
              Forgot password?
            </SwitchLink>
          )}
        </div>
        <PasswordField
          ref={passwordRef}
          id={passwordId}
          autoComplete="current-password"
          readOnly={busy}
          value={state.password}
          onChange={actions.setPassword}
          invalid={Boolean(passwordError)}
          describedBy={describedBy(passwordErrorId)}
        />
        <Message id={passwordErrorId}>{passwordError}</Message>
      </div>

      {/* aria-disabled rather than disabled: a disabled button drops the focus
          out of the sheet, and the flow ignores a second press anyway. */}
      <button type="submit" className="signin-primary" aria-disabled={busy || left > 0 || undefined}>
        {signingIn ? 'Signing in…' : left > 0 ? `Sign in (${formatWait(left)})` : 'Sign in'}
      </button>
      <Message>{errorFor(state, null)}</Message>

      <div className="signin-switch">
        {modeAllowed('code', state.methods) && (
          <SwitchLink onClick={() => actions.mode('code')} disabled={busy}>
            Sign in with a code instead
          </SwitchLink>
        )}
        {modeAllowed('sign-up', state.methods) && (
          <p>
            New here?{' '}
            <SwitchLink onClick={() => actions.mode('sign-up')} disabled={busy}>
              Create an account
            </SwitchLink>
          </p>
        )}
      </div>
    </form>
  )
}
