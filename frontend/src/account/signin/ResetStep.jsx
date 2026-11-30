import { useId, useRef } from 'react'
import CodeInput from '../ui/CodeInput.jsx'
import { CODE_LENGTH, describeDestination, errorFor, noAccountNote } from './flow.js'
import { Heading, Message, PasswordField, describedBy } from './parts.jsx'
import { ResendLine } from './ResendLine.jsx'
import { useStepFocus } from './useStepFocus.js'

/**
 * A forgotten password, second step: the code and the new password. Saving it
 * signs the customer in (and signs out everywhere else).
 */
export default function ResetStep({ state, now, actions, titleId, headingLevel }) {
  const sentId = useId()
  const codeId = useId()
  const codeErrorId = useId()
  const passwordId = useId()
  const passwordHintId = useId()
  const passwordErrorId = useId()
  const codeRef = useRef(null)
  const passwordRef = useRef(null)

  useStepFocus({
    focusOnMount: true,
    first: codeRef,
    error: state.error,
    fields: { code: codeRef, password: passwordRef },
  })

  const busy = Boolean(state.pending)
  const saving = state.pending?.kind === 'reset'
  const codeError = errorFor(state, 'code')
  const passwordError = errorFor(state, 'password')
  const isEmail = state.sentTo?.channel === 'email'
  const noAccount = noAccountNote(state.sentTo)

  const submit = (event) => {
    event.preventDefault()
    actions.submit()
  }

  return (
    <form className="signin-form" noValidate onSubmit={submit} aria-busy={busy || undefined}>
      <Heading level={headingLevel} id={titleId}>
        Choose a new password
      </Heading>
      <p className="signin-lede" id={sentId}>
        If there’s an account with <strong className="signin-destination">{describeDestination(state.sentTo)}</strong>,
        {isEmail
          ? `we’ve sent it a ${CODE_LENGTH}-digit code.`
          : `we’ve sent a ${CODE_LENGTH}-digit code on WhatsApp.`}{' '}
        {noAccount && <>{noAccount} </>}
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
          aria-describedby={describedBy(sentId, codeErrorId)}
        />
        <Message id={codeErrorId}>{codeError}</Message>
      </div>

      <div className="signin-field">
        <label className="signin-label" htmlFor={passwordId}>
          New password
        </label>
        <PasswordField
          ref={passwordRef}
          id={passwordId}
          autoComplete="new-password"
          readOnly={busy}
          value={state.password}
          onChange={actions.setPassword}
          invalid={Boolean(passwordError)}
          describedBy={describedBy(passwordHintId, passwordErrorId)}
        />
        <p className="signin-hint" id={passwordHintId}>
          At least 8 characters
        </p>
        <Message id={passwordErrorId}>{passwordError}</Message>
      </div>

      <button type="submit" className="signin-primary" aria-disabled={busy || undefined}>
        {saving ? 'Saving…' : 'Save and sign in'}
      </button>

      <ResendLine state={state} now={now} onResend={() => actions.resend()} isEmail={isEmail} />

      <Message tone="notice">{state.notice}</Message>
      <Message>{errorFor(state, null)}</Message>
    </form>
  )
}
