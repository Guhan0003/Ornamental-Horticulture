import '../styles/signin.css'
import { Suspense, lazy, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useLocation } from 'react-router-dom'
import AccountButton from './AccountButton.jsx'
import { restoreSession } from './accountApi.js'
import { isLoginPage } from './model/navigation.js'
import { closeSignIn, useSession } from './session.js'
import { useNotice } from './signin/notice.js'

/**
 * Everything accounts add to every public page: restoring the session on load,
 * the account button, the sign-in sheet, the line that confirms a sign-in, and
 * asking a customer about plants that have just arrived.
 * Loaded lazily by App.jsx, and only when accounts are switched on.
 *
 * The sheet is a chunk of its own, fetched the first time it is asked for (or a
 * moment before, when a pointer reaches the Sign in button). Most visitors
 * never sign in, and they never download it.
 */
const loadSheet = () => import('./signin/SignInSheet.jsx')
const SignInSheet = lazy(loadSheet)
// "How is your Peace Lily?", for a customer with plants to rate.
const ReviewNotice = lazy(() => import('../reviews/ReviewNotice.jsx'))

// Once per page load, however many times React mounts this.
let restoring = null
const restoreOnce = () => {
  restoring ??= restoreSession().catch(() => false)
  return restoring
}

export default function AccountShell() {
  const { pathname } = useLocation()
  const { signIn, status } = useSession()
  const notice = useNotice()
  const buttonRef = useRef(null)
  const accountSlot = useAccountSlot(pathname)

  useEffect(() => {
    restoreOnce()
  }, [])

  // Mounted on the first opening and kept, so it can slide away and come back.
  const [sheetWanted, setSheetWanted] = useState(signIn.open)
  if (signIn.open && !sheetWanted) setSheetWanted(true)

  // Going to another page (the back button, say) puts the sheet away. Not on
  // the first render: a page may open it and move in the same moment.
  const lastPath = useRef(pathname)
  useEffect(() => {
    if (lastPath.current === pathname) return
    lastPath.current = pathname
    closeSignIn()
  }, [pathname])

  if (pathname.startsWith('/admin')) return null

  // /login is the sign-in itself; a button to open it there would only repeat it.
  const onLogin = isLoginPage(pathname)

  return (
    <>
      {!onLogin &&
        accountSlot &&
        createPortal(<AccountButton ref={buttonRef} onIntent={loadSheet} />, accountSlot)}

      {sheetWanted && (
        <Suspense fallback={null}>
          <SignInSheet returnFocusTo={buttonRef} />
        </Suspense>
      )}

      {status === 'signed_in' && (
        <Suspense fallback={null}>
          <ReviewNotice />
        </Suspense>
      )}

      {/* Always in the page, so a screen reader notices when words arrive in it. */}
      <p className={`signin-toast${notice ? ' is-shown' : ''}`} role="status" aria-live="polite">
        {notice}
      </p>
    </>
  )
}

/**
 * The right-hand slot in the glass bar, once that bar is on the page. Looked up
 * again on every page change: the bar is not drawn under /admin, so coming back
 * from there is a new slot.
 */
function useAccountSlot(pathname) {
  const [node, setNode] = useState(null)
  useEffect(() => {
    setNode(document.getElementById('topbar-account'))
  }, [pathname])
  return node
}
