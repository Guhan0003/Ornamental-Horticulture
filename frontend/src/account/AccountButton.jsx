import { forwardRef, useEffect, useId, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import Icon from '../components/Icon.jsx'
import { signOut } from './accountApi.js'
import { openSignIn, useSession } from './session.js'
import { accountLabel, displayName, initialOf } from './signin/names.js'
import { showNotice } from './signin/notice.js'

/**
 * The control in the top right of the glass bar. A visitor gets Sign in. A
 * customer gets their initial, and a short menu under it: profile, orders,
 * settings, log out.
 *
 * The menu closes on its own when the page changes, on Esc, and on a tap
 * outside it. Log out leaves for the home page, the same place the logo goes.
 */
const AccountButton = forwardRef(function AccountButton({ onIntent }, ref) {
  const { status, user } = useSession()
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [leaving, setLeaving] = useState(false)
  const rootRef = useRef(null)
  const menuId = useId()

  useEffect(() => {
    setOpen(false)
  }, [pathname])

  useEffect(() => {
    if (!open) return
    const onKey = (event) => {
      if (event.key !== 'Escape') return
      setOpen(false)
      ref?.current?.focus()
    }
    const onPointer = (event) => {
      if (!rootRef.current?.contains(event.target)) setOpen(false)
    }
    document.addEventListener('keydown', onKey)
    document.addEventListener('pointerdown', onPointer)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('pointerdown', onPointer)
    }
  }, [open, ref])

  if (status === 'unknown') return null

  if (status !== 'signed_in') {
    return (
      <div className="account-menu">
        <button
          ref={ref}
          type="button"
          className="account-button"
          aria-haspopup="dialog"
          onClick={() => openSignIn()}
          onPointerEnter={onIntent}
          onFocus={onIntent}
        >
          Sign in
        </button>
      </div>
    )
  }

  const initial = initialOf(user)
  const name = displayName(user)

  async function logOut() {
    if (leaving) return
    setLeaving(true)
    setOpen(false)
    navigate('/', { replace: true })
    try {
      await signOut()
    } catch {
      /* the session is already forgotten here */
    }
    showNotice('You’re signed out.')
  }

  return (
    <div className="account-menu" ref={rootRef}>
      <button
        ref={ref}
        type="button"
        className="account-button account-button--signed-in"
        aria-label={accountLabel(user)}
        aria-haspopup="true"
        aria-expanded={open}
        aria-controls={menuId}
        onClick={() => setOpen((value) => !value)}
      >
        {initial ? (
          <span aria-hidden="true">{initial}</span>
        ) : (
          <Icon name="user" className="account-button__icon" />
        )}
      </button>

      {open && (
        <div className="account-menu__panel" id={menuId}>
          {name && <p className="account-menu__name">{name}</p>}
          {user?.email && <p className="account-menu__email">{user.email}</p>}
          <nav className="account-menu__nav" aria-label="Account">
            <MenuLink to="/account" current={pathname === '/account'}>
              Profile
            </MenuLink>
            <MenuLink to="/orders" current={pathname === '/orders' || pathname.startsWith('/orders/')}>
              Your orders
            </MenuLink>
            <MenuLink to="/account#settings" current={false}>
              Settings
            </MenuLink>
            <button type="button" className="account-menu__item account-menu__item--out" onClick={logOut} disabled={leaving}>
              {leaving ? 'Signing out…' : 'Log out'}
            </button>
          </nav>
        </div>
      )}
    </div>
  )
})

function MenuLink({ to, current, children }) {
  return (
    <Link className="account-menu__item" to={to} aria-current={current ? 'page' : undefined}>
      {children}
    </Link>
  )
}

export default AccountButton
