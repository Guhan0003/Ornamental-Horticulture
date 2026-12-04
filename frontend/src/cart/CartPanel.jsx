import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { openSignIn, useSession } from '../account/session.js'
import { Glyph } from '../components/ContactButton.jsx'
import * as api from '../lib/api.js'
import { formatPrice } from '../lib/commerce.js'
import { useContact } from '../lib/contactStore.js'
import { estimateDelivery, formatRange, isPincode, savePincode, savedPincode } from '../lib/delivery.js'
import { listAction } from '../lib/list.js'
import { cart, saved, useCart, useSavedCount } from './index.js'
import { MAX_ITEMS, MAX_QTY, orderHereState, totals } from './lines.js'
import { Heart } from './SaveButton.jsx'

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`

/**
 * The cart's sheet: the plants, how many of each, what is wrong with any of
 * them, the total, and the two ways to order: "Order here" (checkout on the
 * site, after signing in) and "Order on WhatsApp", which sends it all to the
 * shop as a single message, as before.
 *
 * The same sheet for a guest and a signed-in customer: the store (index.js)
 * decides where the cart lives.
 *
 * A chunk of its own, loaded by CartSheet.jsx once the cart has something in it
 * (or is opened), so a visitor who never adds a plant never downloads it.
 * `returnFocusTo` is the pill, which gets focus back on close when whatever
 * opened the sheet has gone.
 */
export default function CartPanel({ returnFocusTo }) {
  const titleId = useId()
  const pincodeId = useId()
  const { items, open, mode, status } = useCart()
  const savedCount = useSavedCount()
  // The send button is built from the shop's WhatsApp number, so it follows it.
  const contact = useContact()
  const navigate = useNavigate()
  const signedIn = useSession().status === 'signed_in'

  const panelRef = useRef(null)
  const opener = useRef(null)
  const wasOpen = useRef(false)

  // Keeps the sheet on screen while it slides away.
  const [rendered, setRendered] = useState(open)
  const [draft, setDraft] = useState(() => savedPincode() ?? '')
  const [confirmingClear, setConfirmingClear] = useState(false)
  const [paymentConfig, setPaymentConfig] = useState(null)

  const pincode = isPincode(draft) ? draft : null
  const sum = useMemo(() => totals(items), [items])
  // The site's own address goes in, so the message ends with a link to a page of every plant's photo.
  const action = useMemo(
    () => listAction(items, pincode, window.location.origin),
    // `contact` is read inside listAction; listed so a new number rebuilds the link.
    [items, pincode, contact],
  )
  const estimate = useMemo(() => (pincode ? estimateDelivery(pincode) : null), [pincode])

  useEffect(() => {
    if (open) {
      setRendered(true)
      return
    }
    setConfirmingClear(false)
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const timer = setTimeout(() => setRendered(false), reduced ? 0 : 260)
    return () => clearTimeout(timer)
  }, [open])

  // Remember what had focus when the sheet opened, and give it back on close.
  useEffect(() => {
    if (open) {
      opener.current = document.activeElement
      wasOpen.current = true
      return
    }
    if (!wasOpen.current) return
    wasOpen.current = false
    const back = opener.current
    const target = back && back.isConnected && back !== document.body ? back : returnFocusTo.current
    target?.focus?.({ preventScroll: true })
  }, [open, returnFocusTo])

  // Move focus into the sheet once it is on screen, for keyboards and screen readers.
  useEffect(() => {
    if (open && rendered) panelRef.current?.focus({ preventScroll: true })
  }, [open, rendered])

  useEffect(() => {
    if (!open) return
    const onKey = (event) => event.key === 'Escape' && cart.close()
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open])

  // Prices and stock may have changed since the cart was filled, so look again
  // whenever it is opened: a guest's from the shop's plant list, a signed-in
  // customer's from the server. If neither can be reached the cart is left alone.
  useEffect(() => {
    if (!open) return
    if (mode === 'account') {
      cart.refresh()
      return
    }
    let cancelled = false
    api
      .listPlants()
      .then((plants) => !cancelled && cart.refresh(plants))
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [open, mode])

  // Whether the shop takes orders here (CHECKOUT_ENABLED). Until the answer
  // arrives, and if it can't be had, the cart offers WhatsApp only.
  useEffect(() => {
    if (!open) return
    let cancelled = false
    api
      .getPaymentConfig()
      .then((config) => {
        if (!cancelled) setPaymentConfig(config)
      })
      .catch(() => {
        if (!cancelled) setPaymentConfig({ checkout_enabled: false, provider: 'none' })
      })
    return () => {
      cancelled = true
    }
  }, [open])

  const checkoutOn = paymentConfig?.checkout_enabled === true

  if (!rendered) return null

  const state = open ? 'is-open' : 'is-closing'

  function changePincode(event) {
    const value = event.target.value.replace(/\D/g, '').slice(0, 6)
    setDraft(value)
    if (isPincode(value)) savePincode(value)
  }

  // The same moment the chat opens, count each plant as asked about, so the
  // dashboard's WhatsApp taps include plants that were sent as part of a cart.
  // One request for the whole cart, not one per plant.
  function sent() {
    api.recordTaps(items.filter((item) => item.availability !== 'sold_out').map((item) => item.slug))
  }

  // Checkout is for a signed-in customer; a guest signs in first and lands there
  // after, with the phone's cart merged into the account's.
  function orderHere() {
    cart.close()
    if (signedIn) navigate('/checkout')
    else openSignIn({ reason: 'Sign in to place your order', next: '/checkout' })
  }

  function clear() {
    if (!confirmingClear) {
      setConfirmingClear(true)
      return
    }
    setConfirmingClear(false)
    cart.clear()
  }

  return (
    <>
      <div className={`my-list-backdrop ${state}`} onClick={cart.close} aria-hidden="true" />
      <div
        ref={panelRef}
        className={`my-list ${state}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
      >
        <header className="my-list__head">
          <div>
            <h2 id={titleId} className="my-list__title">
              Your cart
            </h2>
            {items.length > 0 && (
              <p className="my-list__sub">
                {plural(sum.plants, 'plant')}
                {sum.soldOut > 0 && ` · ${sum.soldOut} sold out`}
              </p>
            )}
          </div>
          <div className="my-list__actions">
            {items.length > 0 && (
              <button type="button" className="my-list__clear" onClick={clear}>
                {confirmingClear ? 'Tap again to empty' : 'Empty cart'}
              </button>
            )}
            <button type="button" className="my-list__close" aria-label="Close cart" onClick={cart.close}>
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M6 6l12 12M18 6 6 18" />
              </svg>
            </button>
          </div>
        </header>

        {items.length === 0 ? (
          <div className="my-list__empty">
            {mode === 'account' && status === 'loading' ? (
              <p role="status">Loading your cart…</p>
            ) : (
              <p>Your cart is empty. Tap the + on any plant to add it, then send them all to us in one go.</p>
            )}
            {savedCount > 0 && (
              <Link className="my-list__saved-link" to="/saved">
                <Heart filled /> Your saved plants ({savedCount})
              </Link>
            )}
          </div>
        ) : (
          <>
            <ul className="my-list__items">
              {items.map((item) => (
                <CartRow key={item.key} item={item} />
              ))}
            </ul>

            <footer className="my-list__foot">
              <p className="my-list__total">
                <span>Total</span>
                <strong>{sum.priced > 0 ? formatPrice(sum.total, sum.currency) : '—'}</strong>
              </p>
              {sum.unpriced > 0 && (
                <p className="my-list__note">
                  {sum.priced > 0 ? 'Plus ' : ''}
                  {plural(sum.unpriced, 'plant')} on request — we’ll send the price.
                </p>
              )}
              {items.length >= MAX_ITEMS && (
                <p className="my-list__note">A cart holds up to {MAX_ITEMS} plants.</p>
              )}

              <div className="my-list__pin">
                <label className="my-list__label" htmlFor={pincodeId}>
                  Delivery pincode
                </label>
                <input
                  id={pincodeId}
                  className="my-list__pincode"
                  value={draft}
                  onChange={changePincode}
                  inputMode="numeric"
                  pattern="[0-9]*"
                  autoComplete="postal-code"
                  maxLength={6}
                  placeholder="optional"
                />
              </div>
              {estimate && (
                <p className="my-list__estimate" role="status">
                  Estimated delivery <strong>{formatRange(estimate.earliest, estimate.latest)}</strong>
                </p>
              )}

              {checkoutOn && <OrderHere state={orderHereState(items)} onOrder={orderHere} />}
              {action ? (
                <a className="my-list__send my-list__send--whatsapp" href={action.href} target="_blank" rel="noreferrer" onClick={sent}>
                  <Glyph name="whatsapp" className="my-list__send-icon" />
                  Order on WhatsApp
                </a>
              ) : (
                <p className="my-list__note">
                  Everything in the cart is sold out right now. Take those out, or add something else.
                </p>
              )}
              <p className="my-list__hint">
                {checkoutOn
                  ? 'WhatsApp: your list is typed into a message for you.'
                  : 'Typed into WhatsApp for you. Nothing is charged here.'}
              </p>
              {savedCount > 0 && (
                <Link className="my-list__saved-link" to="/saved">
                  <Heart filled /> Your saved plants ({savedCount})
                </Link>
              )}
            </footer>
          </>
        )}
      </div>
    </>
  )
}

/**
 * "Order here": checkout on the site. A plant without a price can't be ordered
 * here (the shop has to price it first), so the button waits and says why.
 */
function OrderHere({ state, onOrder }) {
  const noteId = useId()
  if (state === 'nothing') return null
  const ready = state === 'ready'
  return (
    <>
      <button
        type="button"
        className="my-list__send my-list__order"
        onClick={onOrder}
        disabled={!ready}
        aria-describedby={ready ? undefined : noteId}
      >
        Order here
      </button>
      {!ready && (
        <p id={noteId} className="my-list__note my-list__order-note">
          Order these plants on WhatsApp: one has no price yet, and we’ll tell you on WhatsApp.
        </p>
      )}
    </>
  )
}

/**
 * One line: photo, name and size, price, what is wrong with it, how many, and a
 * way to take it out. A sold-out line can be saved for later instead.
 */
function CartRow({ item }) {
  const sold = item.availability === 'sold_out'
  const priced = item.price_minor != null
  const name = item.size ? `${item.name}, ${item.size}` : item.name

  function saveForLater() {
    saved.save({ slug: item.slug, common_name: item.name, image: item.image, availability: item.availability })
    cart.remove(item)
  }

  return (
    <li className={`my-list__item${sold ? ' is-sold' : ''}${item.pending ? ' is-pending' : ''}`}>
      <span className="my-list__thumb" style={{ backgroundColor: item.image.background || undefined }}>
        {item.image.url && <img src={api.imageSrc(item.image.url)} alt="" loading="lazy" decoding="async" />}
      </span>

      <span className="my-list__info">
        <span className="my-list__name">{item.name}</span>
        {item.size && <span className="my-list__size">{item.size}</span>}
        {!sold && priced && (
          <span className="my-list__price">
            {formatPrice(item.price_minor, item.currency)}
            {item.qty > 1 ? ' each' : ''}
          </span>
        )}
        {item.problems.map((problem) => (
          <span key={problem.code} className={`my-list__problem my-list__problem--${problem.code}`}>
            {problem.message}
          </span>
        ))}
        {!sold && item.qty >= MAX_QTY && <span className="my-list__problem">Up to {MAX_QTY} of each plant.</span>}
        {sold && (
          <button type="button" className="my-list__later" onClick={saveForLater}>
            Save for later
          </button>
        )}
      </span>

      {!sold && (
        <span className="my-list__qty" role="group" aria-label={`How many ${name}`}>
          <button
            type="button"
            aria-label={`One fewer ${name}`}
            disabled={item.qty <= 1}
            onClick={() => cart.setQty(item, item.qty - 1)}
          >
            −
          </button>
          <span>{item.qty}</span>
          <button
            type="button"
            aria-label={`One more ${name}`}
            disabled={item.qty >= (item.max_qty ?? MAX_QTY)}
            onClick={() => cart.setQty(item, item.qty + 1)}
          >
            +
          </button>
        </span>
      )}

      <button
        type="button"
        className="my-list__remove"
        aria-label={`Remove ${name} from cart`}
        onClick={() => cart.remove(item)}
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M6 6l12 12M18 6 6 18" />
        </svg>
      </button>
    </li>
  )
}

