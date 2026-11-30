import { useEffect, useRef } from 'react'
import GoogleButton from './GoogleButton.jsx'
import { errorFor, modeAllowed } from './flow.js'
import { Heading, Message, SwitchLink } from './parts.jsx'

/**
 * The one screen while Google is the only way in (methods.js): it signs in and
 * makes an account alike. A new Google account still agrees to the terms on the
 * next step. Without a client ID (local development), it says so plainly rather
 * than showing an empty card.
 */
export default function GoogleStep({ state, actions, titleId, headingLevel, reason, googleClientId, focusOnMount }) {
  const headingRef = useRef(null)

  // No field to start on, so the heading, when coming back here from the terms.
  useEffect(() => {
    if (focusOnMount) headingRef.current?.focus()
    // Only when the step appears.
  }, [])

  const busy = Boolean(state.pending)

  return (
    <div className="signin-form" aria-busy={busy || undefined}>
      <Heading ref={headingRef} level={headingLevel} id={titleId}>
        Sign in or create an account
      </Heading>
      {reason ? (
        <p className="signin-reason">{reason}</p>
      ) : (
        <p className="signin-lede">Use your Google account. We’ll ask for your mobile number when you order.</p>
      )}

      {googleClientId ? (
        <>
          <GoogleButton
            clientId={googleClientId}
            onCredential={actions.google}
            disabled={busy}
            failedText="Google sign-in isn’t available right now. Please try again in a moment."
          />
          {busy && (
            <p className="signin-google__status" role="status">
              Signing you in…
            </p>
          )}
          <Message>{errorFor(state, 'google')}</Message>
        </>
      ) : (
        <p className="signin-google__unset">Google sign-in isn’t set up yet.</p>
      )}

      <Message>{errorFor(state, null)}</Message>

      {modeAllowed('code', state.methods) && (
        <div className="signin-switch">
          <SwitchLink onClick={() => actions.mode('code')} disabled={busy}>
            Sign in with a code instead
          </SwitchLink>
        </div>
      )}
    </div>
  )
}
