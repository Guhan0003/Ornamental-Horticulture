import { useCallback, useState } from 'react'
import { Navigate, Route, Routes, useNavigate } from 'react-router-dom'
import RequireCustomer from './RequireCustomer.jsx'
import { getState, useSession } from './session.js'
import AccountOverview from './pages/AccountOverview.jsx'
import AddressesPage from './pages/AddressesPage.jsx'
import AddressFormPage from './pages/AddressFormPage.jsx'
import { LeaveContext } from './pages/parts/leaving.js'
import { showNotice } from './pages/parts/notice.js'
import '../styles/account.css'

/**
 * The customer's own pages under /account. Loaded lazily by App.jsx, and only
 * when accounts are switched on.
 *
 *   /account                      the overview: details, checklist, privacy
 *   /account/addresses            saved addresses
 *   /account/addresses/new        add one (takes ?next= to return somewhere)
 *   /account/addresses/:id/edit   change one
 *
 * The address form is a page of its own rather than a dialog over the list. On a
 * phone it is ten fields, a full screen either way; as an address it survives a
 * reload, the back button closes it the way people expect, and checkout can send
 * a customer straight to it and have them come back.
 *
 * Any other address under /account goes to the overview.
 */
export default function AccountRoutes() {
  const navigate = useNavigate()
  const { status } = useSession()
  const [leaving, setLeaving] = useState(false)

  /**
   * Run `action`, which ends with the customer signed out, then go to `to` and
   * say `notice` there. If it fails but has signed them out anyway (signing out
   * forgets the session here even when the server can't be reached), they are
   * still taken out, told `failedNotice(error)`; with no `failedNotice`, or if
   * they are still signed in, the error is thrown back to the page.
   */
  const leave = useCallback(
    async (action, { to = '/', notice = null, failedNotice = null } = {}) => {
      setLeaving(true)
      try {
        await action()
      } catch (error) {
        if (failedNotice && getState().status === 'signed_out') {
          navigate(to, { replace: true })
          showNotice(failedNotice(error))
          return
        }
        setLeaving(false)
        throw error
      }
      navigate(to, { replace: true })
      if (notice) showNotice(notice)
    },
    [navigate],
  )

  // Signed out on purpose and on the way out: hold still until the navigation
  // lands, rather than let RequireCustomer flash the sign-in page.
  if (leaving && status === 'signed_out') {
    return (
      <div className="account-loading" role="status" aria-live="polite">
        One moment…
      </div>
    )
  }

  return (
    <LeaveContext.Provider value={leave}>
      <RequireCustomer>
        <Routes>
          <Route index element={<AccountOverview />} />
          <Route path="addresses" element={<AddressesPage />} />
          <Route path="addresses/new" element={<AddressFormPage />} />
          <Route path="addresses/:id/edit" element={<AddressFormPage />} />
          <Route path="*" element={<Navigate to="/account" replace />} />
        </Routes>
      </RequireCustomer>
    </LeaveContext.Provider>
  )
}
