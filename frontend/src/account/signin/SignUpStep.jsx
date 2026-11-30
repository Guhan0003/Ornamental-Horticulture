import { useId, useRef } from 'react'
import PhoneField from '../ui/PhoneField.jsx'
import { ACCOUNT_EXISTS, NAME_MAX, errorFor, formatWait, sendLeft } from './flow.js'
import {
  ChannelTabs,
  GoogleFirst,
  Heading,
  Message,
  PasswordField,
  SwitchLink,
  TermsCheck,
  describedBy,
} from './parts.jsx'
import { useStepFocus } from './useStepFocus.js'

/**
 * Making an account: Continue with Google on top, or a name, an email or a
 * mobile number (the customer's choice), a password and the terms. "Create
 * account" sends a code to the one chosen; the next step takes it, and only then
 * is the account made. The other contact can be added later from the account
 * page.
 */
export default function SignUpStep({ state, now, actions, titleId, headingLevel, googleClientId, focusOnMount }) {
  const ids = {
    name: useId(),
    nameError: useId(),
    contact: useId(),
    contactError: useId(),
    password: useId(),
    passwordHint: useId(),
    passwordError: useId(),
    terms: useId(),
    termsError: useId(),
  }
  const refs = {
    name: useRef(null),
    contact: useRef(null),
    password: useRef(null),
    terms: useRef(null),
  }

  const isEmail = state.channel !== 'phone'
  useStepFocus({
    focusOnMount,
    first: refs.name,
    error: state.error,
    fields: { name: refs.name, email: refs.contact, phone: refs.contact, password: refs.password, terms: refs.terms },
  })

  const busy = Boolean(state.pending)
  const sending = state.pending?.kind === 'signup-send'
  const left = sendLeft(state, now)
  const contactField = isEmail ? 'email' : 'phone'
  const errors = {
    name: errorFor(state, 'name'),
    contact: errorFor(state, contactField),
    password: errorFor(state, 'password'),
    terms: errorFor(state, 'terms'),
  }

  // A taken email or mobile: the way out is to sign in with it.
  const taken = state.error?.code === ACCOUNT_EXISTS && state.error.field === contactField ? state.error : null

  const submit = (event) => {
    event.preventDefault()
    actions.submit()
  }

  return (
    <form className="signin-form" noValidate onSubmit={submit} aria-busy={busy || undefined}>
      <Heading level={headingLevel} id={titleId}>
        Create your account
      </Heading>

      <GoogleFirst state={state} actions={actions} googleClientId={googleClientId} />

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

      <ChannelTabs legend="Sign up with my" channel={state.channel} onChange={actions.chooseChannel} disabled={busy} />

      <div className="signin-field">
        <label className="signin-label" htmlFor={ids.contact}>
          {isEmail ? 'Email address' : 'Mobile number'}
        </label>
        {isEmail ? (
          <input
            ref={refs.contact}
            id={ids.contact}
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
            aria-invalid={errors.contact ? true : undefined}
            aria-describedby={describedBy(ids.contactError)}
            aria-required="true"
          />
        ) : (
          <PhoneField
            ref={refs.contact}
            id={ids.contact}
            placeholder="98765 43210"
            readOnly={busy}
            value={state.phone}
            onChange={actions.setPhone}
            invalid={Boolean(errors.contact)}
            aria-describedby={describedBy(ids.contactError)}
            aria-required="true"
          />
        )}
        <p className="signin-hint">
          {isEmail
            ? 'We’ll send a code to your email to make sure it’s yours.'
            : 'We’ll send a code on WhatsApp to make sure the number is yours.'}
        </p>
        <Message id={ids.contactError}>{errors.contact}</Message>
        {taken && (
          <SwitchLink className="signin-link signin-field-action" onClick={() => actions.mode('sign-in', taken.identifier)}>
            Sign in instead
          </SwitchLink>
        )}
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
        {sending ? 'Sending code…' : left > 0 ? `Create account (${formatWait(left)})` : 'Create account'}
      </button>
      {/* What the server said when the code could not go out, e.g. mobile codes not available yet. */}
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
