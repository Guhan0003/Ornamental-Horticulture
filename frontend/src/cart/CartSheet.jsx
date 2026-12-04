import { Suspense, lazy, useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { cart, saved, useCart, useSaved, useSavedCount } from './index.js'
import { Heart } from './SaveButton.jsx'
import '../styles/mylist.css'

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`

// The sheet itself is a chunk of its own (see CartPanel.jsx).
const loadPanel = () => import('./CartPanel.jsx')
const CartPanel = lazy(loadPanel)

/**
 * The cart, on every public page: a pill that appears once there is something
 * in it and opens the cart's sheet (CartPanel.jsx). With an empty cart and some
 * saved plants, the pill becomes a ♡ that goes to them instead.
 *
 * Also here, because it is mounted once for the whole site: the line that says
 * what just happened ("Peace lily added to your cart", or why something could
 * not be done), read out by screen readers as it changes.
 *
 * Hidden in the admin.
 */
export default function CartSheet() {
  const location = useLocation()
  const { items, open } = useCart()
  const savedCount = useSavedCount()
  const pillRef = useRef(null)
  const filled = items.length > 0

  // Mounted on the first opening and kept, so it can slide away and come back.
  const [panelWanted, setPanelWanted] = useState(open)
  if (open && !panelWanted) setPanelWanted(true)

  // Going to another page puts the cart away.
  useEffect(() => {
    cart.close()
  }, [location.pathname])

  // Fetch the sheet's code once there is a cart to open, while the phone is
  // idle, so the first tap on the pill opens it without waiting.
  useEffect(() => {
    if (!filled) return
    const idle = window.requestIdleCallback ?? ((run) => setTimeout(run, 1200))
    idle(() => loadPanel().catch(() => {}))
  }, [filled])

  if (location.pathname.startsWith('/admin')) return null

  // Amplify adds a closing slash to /saved (the build writes it as a folder).
  const onSaved = /^\/saved\/?$/.test(location.pathname)

  return (
    <>
      <CartToast />

      {filled ? (
        <button
          ref={pillRef}
          type="button"
          className="my-list-pill"
          aria-haspopup="dialog"
          aria-label={`Cart, ${plural(items.length, 'plant')}`}
          onClick={cart.open}
        >
          <BagIcon />
          <span>Cart</span>
          {/* Keyed on the count, so it pops each time a plant is added. */}
          <span key={items.length} className="my-list-pill__count" aria-hidden="true">
            {items.length}
          </span>
        </button>
      ) : (
        savedCount > 0 &&
        !onSaved && (
          <Link className="my-list-pill" to="/saved" aria-label={`Saved plants, ${savedCount}`}>
            <span className="my-list-pill__heart">
              <Heart filled />
            </span>
            <span>Saved</span>
            <span key={savedCount} className="my-list-pill__count" aria-hidden="true">
              {savedCount}
            </span>
          </Link>
        )
      )}

      {panelWanted && (
        <Suspense fallback={null}>
          <CartPanel returnFocusTo={pillRef} />
        </Suspense>
      )}
    </>
  )
}

const BagIcon = () => (
  <svg className="my-list-pill__icon" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M5.5 8.5h13l-1 11h-11l-1-11Z" />
    <path d="M9 8.5V7a3 3 0 0 1 6 0v1.5" />
  </svg>
)

/**
 * What just happened to the cart or the saved plants, in one line at the top
 * of the screen: shown for a few seconds, and always in the page as a polite
 * live region, so a screen reader hears "Peace lily added to your cart" or why
 * something could not be done.
 */
function CartToast() {
  const fromCart = useCart().message
  const fromSaved = useSaved().message
  const [shown, setShown] = useState(null)
  const lastId = useRef(0)

  // The newer of the two, and only ever something newer than what was last
  // shown: message ids are shared by both stores and only grow.
  useEffect(() => {
    const latest = [fromCart && { ...fromCart, from: cart }, fromSaved && { ...fromSaved, from: saved }]
      .filter(Boolean)
      .sort((a, b) => b.id - a.id)[0]
    if (!latest || latest.id <= lastId.current) return
    lastId.current = latest.id
    setShown(latest)
  }, [fromCart, fromSaved])

  useEffect(() => {
    if (!shown) return
    const timer = setTimeout(
      () => {
        shown.from.dismiss(shown.id)
        setShown(null)
      },
      shown.tone === 'error' ? 7000 : 3200,
    )
    return () => clearTimeout(timer)
  }, [shown])

  return (
    <p
      className={`cart-toast${shown ? ' is-shown' : ''}${shown?.tone === 'error' ? ' is-error' : ''}`}
      role="status"
      aria-live="polite"
    >
      {shown?.text}
    </p>
  )
}
