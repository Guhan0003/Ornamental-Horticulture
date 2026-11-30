import '../styles/signin.css'
import { forwardRef } from 'react'
import { Link, useLocation } from 'react-router-dom'
import Icon from '../components/Icon.jsx'
import { openSignIn, useSession } from './session.js'
import { accountLabel, initialOf } from './signin/names.js'

/**
 * The small control in the top right corner of every public page: "Sign in"
 * for a visitor, their initial (a link to /account) once they are signed in.
 *
 * It sits at the very top of the page and scrolls away with it, because the
 * plants are what people came for: nothing about an account should follow them
 * down the shop. While the session is still being restored after a reload it
 * draws nothing, so a signed-in customer never sees "Sign in" flash first.
 *
 * `onIntent` is called when a pointer or the keyboard comes near the Sign in
 * button, so the sheet's code can start downloading before the tap.
 */
const AccountButton = forwardRef(function AccountButton({ onIntent }, ref) {
  const { status, user } = useSession()
  const { pathname } = useLocation()

  if (status === 'unknown') return null

  if (status === 'signed_in') {
    const initial = initialOf(user)
    const here = pathname === '/account' || pathname.startsWith('/account/')
    return (
      <Link
        ref={ref}
        to="/account"
        className="account-button account-button--signed-in"
        aria-label={accountLabel(user)}
        aria-current={here ? 'page' : undefined}
      >
        {initial ? (
          <span aria-hidden="true">{initial}</span>
        ) : (
          <Icon name="user" className="account-button__icon" />
        )}
      </Link>
    )
  }

  return (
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
  )
})

export default AccountButton
