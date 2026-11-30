import { useId, useRef } from 'react'
import PhoneField from '../ui/PhoneField.jsx'
import { ACCOUNT_EXISTS, NAME_MAX, errorFor, formatWait, sendLeft } from './flow.js'
import { Heading, Message, PasswordField, SwitchLink, TermsCheck, describedBy } from './parts.jsx'
import { useStepFocus } from './useStepFocus.js'

/**
 * Making an account: a name, an email, a mobile number and a password, and the
 * terms. "Create account" sends a code to the email and another to the mobile;
 * the next step takes both, and only then is the account made.
 */
export default function SignUpStep({ state, now, actions, titleId, headingLevel, focusOnMount }) {
  const ids = {
    name: useId(),
    nameError: useId(),
    email: useId(),
    emailError: useId(),
    phone: useId(),
    phoneError: useId(),
    password: useId(),
    passwordHint: useId(),
    passwordError: useId(),
    terms: useId(),
    termsError: useId(),
  }
  const refs = {
    name: useRef(null),
    email: useRef(null),
    phone: useRef(null),
    password: useRef(null),
    terms: useRef(null),
  }

  useStepFocus({ focusOnMount, first: refs.name, error: state.error, fields: refs })

  const busy = Boolean(state.pending)
  const sending = state.pending?.kind === 'signup-send'
  const left = sendLeft(state, now)
  const errors = {
    name: errorFor(state, 'name'),
    email: errorFor(state, 'email'),
    phone: errorFor(state, 'phone'),
    password: errorFor(state, 'password'),
    terms: errorFor(state, 'terms'),
  }

  // A taken email or mobile: the way out is to sign in with it.
  const taken = state.error?.code === ACCOUNT_EXISTS ? state.error : null
  const signInInstead = (field) =>
    taken?.field === field && (
      <SwitchLink className="signin-link signin-field-action" onClick={() => actions.mode('sign-in', taken.identifier)}>
        Sign in instead
      </SwitchLink>
    )

  const submit = (event) => {
    event.preventDefault()
    actions.submit()
  }

  return (
    <form className="signin-form" noValidate onSubmit={submit} aria-busy={busy || undefined}>
      <Heading level={headingLevel} id={titleId}>
        Create your account
      </Heading>
      <p className="signin-lede">We’ll send a code to your email and another to your mobile on WhatsApp, to make sure they’re yours.</p>

      <div className="signin-field">
        <label className="signin-label" htmlFor={ids.name}>
          Your name
        </label>
        <input
          ref={refs.name}
          id={ids.name}
          className="signin-input"
          type="text"
          autoComplete="name"
          maxLength={NAME_MAX}
          readOnly={busy}
          value={state.name}
          onChange={(event) => actions.setName(event.target.value)}
          aria-invalid={errors.name ? true : undefined}
          aria-describedby={describedBy(ids.nameError)}
          aria-required="true"
        />
        <Message id={ids.nameError}>{errors.name}</Message>
      </div>

      <div className="signin-field">
        <label className="signin-label" htmlFor={ids.email}>
          Email address
        </label>
        <input
          ref={refs.email}
          id={ids.email}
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
          aria-invalid={errors.email ? true : undefined}
          aria-describedby={describedBy(ids.emailError)}
          aria-required="true"
        />
        <Message id={ids.emailError}>{errors.email}</Message>
        {signInInstead('email')}
      </div>

      <div className="signin-field">
        <label className="signin-label" htmlFor={ids.phone}>
          Mobile number
        </label>
        <PhoneField
          ref={refs.phone}
          id={ids.phone}
          placeholder="98765 43210"
          readOnly={busy}
          value={state.phone}
          onChange={actions.setPhone}
          invalid={Boolean(errors.phone)}
          aria-describedby={describedBy(ids.phoneError)}
          aria-required="true"
        />
        <Message id={ids.phoneError}>{errors.phone}</Message>
        {signInInstead('phone')}
      </div>

      <div className="signin-field">
        <label className="signin-label" htmlFor={ids.password}>
          Password
        </label>
        <PasswordField
          ref={refs.password}
          id={ids.password}
          autoComplete="new-password"
          readOnly={busy}
          value={state.password}
          onChange={actions.setPassword}
          invalid={Boolean(errors.password)}
          describedBy={describedBy(ids.passwordHint, ids.passwordError)}
        />
        <p className="signin-hint" id={ids.passwordHint}>
          At least 8 characters
        </p>
        <Message id={ids.passwordError}>{errors.password}</Message>
      </div>

      <TermsCheck
        ref={refs.terms}
        id={ids.terms}
        checked={state.agreed}
        onChange={actions.setAgreed}
        invalid={Boolean(errors.terms)}
        errorId={ids.termsError}
      />
      <Message id={ids.termsError}>{errors.terms}</Message>

      <button type="submit" className="signin-primary" aria-disabled={busy || left > 0 || undefined}>
        {sending ? 'Sending codes…' : left > 0 ? `Create account (${formatWait(left)})` : 'Create account'}
      </button>
      <Message>{errorFor(state, null)}</Message>

      <p className="signin-switch">
        <span>
          Already have an account?{' '}
          <SwitchLink onClick={() => actions.mode('sign-in')}>Sign in</SwitchLink>
        </span>
      </p>
    </form>
  )
}
