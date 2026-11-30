import { useId, useRef } from 'react'
import CodeInput from '../ui/CodeInput.jsx'
import { CODE_LENGTH, describeDestination, errorFor, signupWait } from './flow.js'
import { Heading, Message, describedBy } from './parts.jsx'
import { ResendLine } from './ResendLine.jsx'
import { useStepFocus } from './useStepFocus.js'

/**
 * Making an account, second step: the code sent to the email or mobile chosen.
 * It goes in by itself with the last digit; a wrong one empties the box, and
 * the account is made only when it is right.
 */
export default function SignUpCodesStep({ state, now, actions, titleId, headingLevel }) {
  const leadId = useId()
  const codeId = useId()
  const errorId = useId()
  const codeRef = useRef(null)

  useStepFocus({ focusOnMount: true, first: codeRef, error: state.error, fields: { 'signup-code': codeRef } })

  const busy = Boolean(state.pending)
  const creating = state.pending?.kind === 'signup'
  const isEmail = state.signupSentTo?.channel !== 'phone'
  const codeError = errorFor(state, 'signup-code')

  const submit = (event) => {
    event.preventDefault()
    actions.submit()
  }

  return (
    <form className="signin-form" noValidate onSubmit={submit} aria-busy={busy || undefined}>
      <Heading level={headingLevel} id={titleId}>
        {isEmail ? 'Confirm your email' : 'Confirm your mobile'}
      </Heading>
      <p className="signin-lede" id={leadId}>
        We sent a {CODE_LENGTH}-digit code {isEmail ? 'to' : 'on WhatsApp to'}{' '}
        <strong className="signin-destination">{describeDestination(state.signupSentTo)}</strong>.{' '}
        <button
          type="button"
          className="signin-link"
          onClick={actions.change}
          aria-label={isEmail ? 'Change the email address' : 'Change the mobile number'}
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
          value={state.signupCode}
          onChange={actions.setSignupCode}
          invalid={Boolean(codeError)}
          readOnly={busy}
          aria-describedby={describedBy(leadId, errorId)}
        />
        <Message id={errorId}>{codeError}</Message>
      </div>

      <button type="submit" className="signin-primary" aria-disabled={busy || undefined}>
        {creating ? 'Creating your account…' : 'Create account'}
      </button>

      <ResendLine
        state={state}
        now={now}
        onResend={() => actions.resend()}
        isEmail={isEmail}
        wait={signupWait(state)}
        resending={state.pending?.kind === 'signup-resend'}
      />

      <Message tone="notice">{state.notice}</Message>
      <Message>{errorFor(state, null)}</Message>
    </form>
  )
}
