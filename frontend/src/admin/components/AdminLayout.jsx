import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import Leaf from '../../components/Leaf.jsx'
import * as api from '../../lib/api.js'
import { useAuth } from '../AuthContext.jsx'
import { usePendingReviews } from '../reviews/usePendingReviews.js'

// How often the bar checks for orders the shop hasn't opened yet. The Orders
// page itself looks every 15 seconds and tells the bar straight away.
const UNSEEN_EVERY_MS = 60_000

/**
 * How many orders the shop hasn't opened yet, for "Orders 3" in the bar:
 * checked on every move between pages and once a minute, and told by the
 * Orders page whenever it looks. A rejected session stops it and signs out.
 */
function useUnseenOrders(signOut) {
  const { pathname } = useLocation()
  const [unseen, setUnseen] = useState(0)

  useEffect(() => {
    let stopped = false
    const check = () =>
      api
        .getOrderSummary()
        .then((summary) => !stopped && setUnseen(summary.unseen))
        .catch((err) => {
          if (err.status === 401 && !stopped) {
            stopped = true
            signOut()
          }
        })
    check()
    const timer = setInterval(() => !stopped && check(), UNSEEN_EVERY_MS)
    return () => {
      stopped = true
      clearInterval(timer)
    }
  }, [pathname, signOut])

  useEffect(() => {
    const told = (event) => setUnseen(event.detail)
    window.addEventListener('orders:unseen', told)
    return () => window.removeEventListener('orders:unseen', told)
  }, [])

  return unseen
}

export default function AdminLayout() {
  const { user, signOut } = useAuth()
  const unseen = useUnseenOrders(signOut)
  const pending = usePendingReviews()

  return (
    <div className="admin">
      <header className="admin__bar">
        <div className="admin__brand">
          <Leaf className="admin__leaf" />
          <span>StomatalWorld</span>
        </div>

        <nav className="admin__nav" aria-label="Admin">
          <NavLink to="/admin" end>
            All plants
          </NavLink>
          <NavLink to="/admin/new">Add plant</NavLink>
          <NavLink to="/admin/orders">
            Orders
            {unseen > 0 && (
              <span className="admin__count" aria-label={`${unseen} unseen`}>
                {unseen}
              </span>
            )}
          </NavLink>
          <NavLink to="/admin/reviews">
            Reviews
            {pending > 0 && (
              <span className="admin__count" aria-label={`${pending} waiting`}>
                {pending}
              </span>
            )}
          </NavLink>
          <NavLink to="/admin/settings">Settings</NavLink>
          <NavLink to="/admin/payments">Payments</NavLink>
        </nav>

        <div className="admin__account">
          <span className="admin__who">{user?.email}</span>
          <button type="button" className="btn btn--ghost btn--small" onClick={signOut}>
            Sign out
          </button>
        </div>
      </header>

      <main className="admin__body">
        <Outlet />
      </main>
    </div>
  )
}
