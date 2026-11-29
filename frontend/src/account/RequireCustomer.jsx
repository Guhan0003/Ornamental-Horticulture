import { Navigate, useLocation } from 'react-router-dom'
import { useSession } from './session.js'

/**
 * Shows its children to a signed-in customer only.
 *
 * While the session is still being restored after a reload it shows a quiet
 * placeholder rather than bouncing a signed-in customer to the sign-in page for a
 * split second. Signed out, it sends them to /login and back here afterwards.
 */
export default function RequireCustomer({ children }) {
  const { status } = useSession()
  const location = useLocation()

  if (status === 'unknown') {
    return (
      <div className="account-loading" role="status" aria-live="polite">
        Loading your account…
      </div>
    )
  }
  if (status === 'signed_out') {
    const next = `${location.pathname}${location.search}`
    return <Navigate to={`/login?next=${encodeURIComponent(next)}`} replace />
  }
  return children
}
