import { useId, useRef } from 'react'
import CodeInput from '../ui/CodeInput.jsx'
import { CODE_LENGTH, describeDestination, errorFor, modeAllowed, noAccountNote } from './flow.js'
import { Heading, Message, SwitchLink, describedBy } from './parts.jsx'
import { ResendLine } from './ResendLine.jsx'
import { useStepFocus } from './useStepFocus.js'

/**
 * Signing in with a code, second step: the code. It goes in by itself when the
 * last digit is typed (or the phone fills it in), and a wrong one empties the
 * box with the reason beside it.
 *
 * The server answers the same whether or not there is an account at that
 * address (so no one can find out who shops here), so this says the code went
 * "if" there is one, and offers to make one. An email with no account is sent a
 * link to make one instead, so for an email it says that too.
 */
export default function CodeStep({ state, now, actions, titleId, headingLevel }) {
  const codeId = useId()
  const sentId = useId()
  const errorId = useId()
  const codeRef = useRef(null)

  // Straight to the box on arrival, and back to it after a wrong code empties it.
  useStepFocus({ focusOnMount: true, first: codeRef, error: state.error, fields: { code: codeRef } })

  const busy = Boolean(state.pending)
  const checking = state.pending?.kind === 'verify'
  const codeError = errorFor(state, 'code')
  const isEmail = state.sentTo?.channel === 'email'
  const noAccount = noAccountNote(state.sentTo)

  const submit = (event) => {
    event.preventDefault()
    actions.submit()
  }

  return (
    <form className="signin-form" noValidate onSubmit={submit} aria-busy={busy || undefined}>
      <Heading level={headingLevel} id={titleId}>
        Enter your code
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
          aria-describedby={describedBy(sentId, errorId)}
        />
        <Message id={errorId}>{codeError}</Message>
      </div>

      <button type="submit" className="signin-primary" aria-disabled={busy || undefined}>
        {checking ? 'Checking…' : 'Sign in'}
      </button>

      <ResendLine state={state} now={now} onResend={() => actions.resend()} isEmail={isEmail} />

      <Message tone="notice">{state.notice}</Message>
      <Message>{errorFor(state, null)}</Message>

      {modeAllowed('sign-up', state.methods) && (
        <p className="signin-switch">
          <span>
            No account yet?{' '}
            <SwitchLink onClick={() => actions.mode('sign-up')} disabled={checking}>
              Create an account
            </SwitchLink>
          </span>
        </p>
      )}
    </form>
  )
}
