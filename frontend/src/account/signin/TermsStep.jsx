import { useEffect, useId, useRef } from 'react'
import { errorFor } from './flow.js'
import { Heading, Message, TermsCheck } from './parts.jsx'
import { useStepFocus } from './useStepFocus.js'

/**
 * Only for a new Google account: the server will not make one until the
 * customer has agreed to the terms and the privacy policy, and it says so with
 * `terms_required`. Google's credential is still good, so agreeing here
 * finishes the sign-in without asking Google again.
 */
export default function TermsStep({ state, actions, titleId, headingLevel }) {
  const agreeId = useId()
  const errorId = useId()
  const headingRef = useRef(null)
  const agreeRef = useRef(null)

  // The heading, not the box: it is what tells a screen reader why this step appeared.
  useEffect(() => {
    headingRef.current?.focus()
  }, [])
  useStepFocus({ focusOnMount: false, error: state.error, fields: { terms: agreeRef } })

  const busy = Boolean(state.pending)
  const agreeError = errorFor(state, 'terms')

  const submit = (event) => {
    event.preventDefault()
    actions.submit()
  }

  return (
    <form className="signin-form" noValidate onSubmit={submit} aria-busy={busy || undefined}>
      <Heading ref={headingRef} level={headingLevel} id={titleId}>
        Create your account
      </Heading>
      <p className="signin-lede">There’s no account for that Google address yet. One more step makes it.</p>

      <TermsCheck
        ref={agreeRef}
        id={agreeId}
        checked={state.agreed}
        onChange={actions.setAgreed}
        invalid={Boolean(agreeError)}
        errorId={errorId}
      />
      <Message id={errorId}>{agreeError}</Message>

      <button type="submit" className="signin-primary" aria-disabled={busy || undefined}>
        {busy ? 'Creating your account…' : 'Create my account'}
      </button>
      <button type="button" className="signin-link signin-back" onClick={actions.change}>
        Back
      </button>

      <Message>{errorFor(state, null)}</Message>
    </form>
  )
}
