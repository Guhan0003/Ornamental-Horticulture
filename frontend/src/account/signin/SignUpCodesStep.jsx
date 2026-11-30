import { useEffect, useId, useRef } from 'react'
import CodeInput from '../ui/CodeInput.jsx'
import { CODE_LENGTH, describeDestination, errorFor, signupWait } from './flow.js'
import { Heading, Message, describedBy } from './parts.jsx'
import { ResendLine } from './ResendLine.jsx'
import { useStepFocus } from './useStepFocus.js'

/**
 * Making an account, second step: the code sent to the email and the one sent
 * to the mobile, each with its own "Resend". The account is made when both are
 * right; a wrong one empties only its own box.
 */
export default function SignUpCodesStep({ state, now, actions, titleId, headingLevel }) {
  const leadId = useId()
  const emailRef = useRef(null)
  const phoneRef = useRef(null)

  useStepFocus({
    focusOnMount: true,
    first: emailRef,
    error: state.error,
    fields: { 'email-code': emailRef, 'phone-code': phoneRef },
  })

  // The email code done and the mobile one not started: on to it.
  const emailDone = state.emailCode.length === CODE_LENGTH
  useEffect(() => {
    if (emailDone && !state.phoneCode && document.activeElement === emailRef.current) phoneRef.current?.focus()
  }, [emailDone, state.phoneCode])

  const busy = Boolean(state.pending)
  const creating = state.pending?.kind === 'signup'

  const submit = (event) => {
    event.preventDefault()
    actions.submit()
  }

  return (
    <form className="signin-form" noValidate onSubmit={submit} aria-busy={busy || undefined}>
      <Heading level={headingLevel} id={titleId}>
        Confirm your email and mobile
      </Heading>
      <p className="signin-lede" id={leadId}>
        Enter the {CODE_LENGTH}-digit codes we sent. The mobile one comes on WhatsApp.{' '}
        <button type="button" className="signin-link" onClick={actions.change} aria-label="Change your details">
          Change
        </button>
      </p>

      <div className="signin-codes">
        {[
          ['email', emailRef, state.emailCode],
          ['phone', phoneRef, state.phoneCode],
        ].map(([channel, ref, value]) => (
          <CodeField
            key={channel}
            channel={channel}
            inputRef={ref}
            value={value}
            state={state}
            now={now}
            actions={actions}
            leadId={leadId}
            busy={busy}
          />
        ))}
      </div>

      <button type="submit" className="signin-primary" aria-disabled={busy || undefined}>
        {creating ? 'Creating your account…' : 'Create account'}
      </button>

      <Message tone="notice">{state.notice}</Message>
      <Message>{errorFor(state, null)}</Message>
    </form>
  )
}

function CodeField({ channel, inputRef, value, state, now, actions, leadId, busy }) {
  const id = useId()
  const errorId = useId()
  const isEmail = channel === 'email'
  const error = errorFor(state, `${channel}-code`)
  const destination = describeDestination({ channel, destination: state.signupSentTo[channel] ?? '' })

  return (
    <div className="signin-field signin-code-field">
      <label className="signin-label" htmlFor={id}>
        {isEmail ? 'Email code' : 'Mobile code'}
        <span className="signin-label__sub">
          sent to <span className="signin-destination">{destination}</span>
        </span>
      </label>
      <CodeInput
        ref={inputRef}
        id={id}
        length={CODE_LENGTH}
        value={value}
        onChange={(digits) => actions.setSignupCode(channel, digits)}
        invalid={Boolean(error)}
        readOnly={busy}
        aria-describedby={describedBy(errorId, leadId)}
      />
      <Message id={errorId}>{error}</Message>
      <ResendLine
        state={state}
        now={now}
        onResend={() => actions.resend(channel)}
        wait={signupWait(state, channel)}
        resending={state.pending?.kind === 'signup-resend' && state.pending.request.channel === channel}
        what={isEmail ? 'email code' : 'mobile code'}
        prompt={isEmail ? 'Not there? Check spam, or' : 'Not there? Check WhatsApp, or'}
      />
    </div>
  )
}
