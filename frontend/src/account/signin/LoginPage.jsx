import '../../styles/signin.css'
import { useEffect, useId, useRef } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router-dom'
import { useSession } from '../session.js'
import { safeNext } from './flow.js'
import { signedInNotice } from './names.js'
import { showNotice } from './notice.js'
import SignInFlow from './SignInFlow.jsx'

/**
 * /login: the full-page sign-in, where RequireCustomer sends a signed-out
 * customer, returning them to `?next=` afterwards.
 *
 * The same flow as the sheet. Already signed in, it goes straight on.
 */
export default function LoginPage() {
  const { status, user } = useSession()
  const [params] = useSearchParams()
  const titleId = useId()
  const next = safeNext(params.get('next')) ?? '/account'

  useEffect(() => {
    const previous = document.title
    document.title = 'Sign in — StomatalWorld'
    return () => {
      document.title = previous
    }
  }, [])

  // Whether they signed in here, rather than arriving already signed in.
  const signedOutHere = useRef(status !== 'signed_in')

  if (status === 'unknown') {
    return (
      <div className="account-loading" role="status" aria-live="polite">
        Loading…
      </div>
    )
  }

  if (status === 'signed_in') {
    return (
      <>
        {signedOutHere.current && <Confirm user={user} />}
        <Navigate to={next} replace />
      </>
    )
  }

  return (
    <main className="page signin-page">
      <div className="glow" aria-hidden="true" />
      <div className="signin-page__panel">
        <SignInFlow titleId={titleId} headingLevel={1} />
      </div>
      <p className="signin-page__back">
        <Link to="/">← Back to the plants</Link>
      </p>
    </main>
  )
}

/**
 * Says "Signed in as …" on the way out. The session store turns signed in the
 * moment the server answers, so this page is replaced before the flow reaches
 * its own end; the line is shown from here instead.
 */
function Confirm({ user }) {
  useEffect(() => {
    showNotice(signedInNotice(user))
  }, [user])
  return null
}
