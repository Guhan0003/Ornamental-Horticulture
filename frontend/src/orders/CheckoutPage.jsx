import { useCallback, useEffect, useId, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  checkoutPreview,
  createAddress,
  getProfile,
  listAddresses,
  placeOrder,
  updateProfile,
} from '../account/accountApi.js'
import { addressLines, defaultAddress, emptyDraft, formatPhone, toPayload, canAddAddress } from '../account/model/address.js'
import { contactStatus, validateName, verifyPrefill, NAME_MAX } from '../account/model/profile.js'
import { AccountPage, LoadError, Section, Skeleton } from '../account/pages/parts/Layout.jsx'
import { usePageTitle } from '../account/pages/parts/hooks.js'
import AddressForm from '../account/pages/addresses/AddressForm.jsx'
import VerifyFlow from '../account/pages/overview/VerifyFlow.jsx'
import { MAX_QTY, buyNowPath, readBuyNow, stepQuantity } from '../buy/model.js'
import { cart } from '../cart/index.js'
import { pagePath } from '../lib/paths.js'
import { Lines, Totals } from './parts.jsx'
import '../styles/buy.css'
import {
  afterPlacing,
  attemptFingerprint,
  attemptKey,
  changedPrices,
  forgetAttempt,
  money,
  placeRefusal,
} from './model.js'

const NOTE_MAX = 500

const session = () => {
  try {
    return globalThis.sessionStorage ?? null
  } catch {
    return null
  }
}

/**
 * /checkout: one page, in the order a courier needs things. Who to ring (a name
 * and a verified mobile), where to bring the plants, and what is in the order,
 * then "Place order".
 *
 * Each part opens itself when it is what stands in the way (the server's
 * `blockers`), and can be finished right here: the mobile is verified with the
 * account page's own flow, an address is added with its own form. The review
 * reads the server's preview, never the phone's copy of the cart, so the total
 * shown is the total charged.
 *
 * /checkout?buy=<plant>&size=<id>&qty=<n> is a plant's "Buy now": the same page
 * for that one plant, with how many to choose here; the cart is left as it is.
 */
export default function CheckoutPage() {
  usePageTitle('Checkout')
  const navigate = useNavigate()
  const [search] = useSearchParams()
  // Buy now's plant, or null for the cart. Read through a ref by the requests,
  // so choosing how many asks for a new preview without reloading the page.
  const [buyNow, setBuyNow] = useState(() => readBuyNow(search))
  const buyNowRef = useRef(buyNow)

  const [load, setLoad] = useState({ status: 'loading', error: null })
  const [profile, setProfile] = useState(null)
  const [addresses, setAddresses] = useState([])
  const [preview, setPreview] = useState(null)
  const [addressId, setAddressId] = useState(null)
  const [note, setNote] = useState('')
  const [placing, setPlacing] = useState(false)
  const [alert, setAlert] = useState(null)
  const [priceChange, setPriceChange] = useState(null)
  const [open, setOpen] = useState({ name: false, contact: false, address: false })
  const reviewRef = useRef(null)
  const alertRef = useRef(null)

  /** Read the preview again, for this address (null: the default). */
  const refreshPreview = useCallback(async (wanted) => {
    const fresh = await checkoutPreview(wanted ?? null, buyNowRef.current)
    setPreview(fresh)
    setAddressId(fresh.address_id)
    return fresh
  }, [])

  const loadAll = useCallback(
    async (wanted = null) => {
      setLoad((current) => ({ ...current, status: current.status === 'ready' ? 'ready' : 'loading', error: null }))
      try {
        // The cart may still be merging the phone's plants in after sign-in, or
        // sending a change: wait for it, so the preview is of the cart they see.
        await cart.refresh().catch(() => {})
        const [me, saved] = await Promise.all([getProfile(), listAddresses()])
        setProfile(me)
        setAddresses(saved)
        const fresh = await refreshPreview(wanted)
        setOpen({
          name: fresh.blockers.includes('name_required'),
          contact: fresh.blockers.includes('phone_required') || fresh.blockers.includes('email_required'),
          address: saved.length === 0,
        })
        setLoad({ status: 'ready', error: null })
      } catch (error) {
        setLoad({ status: 'error', error })
      }
    },
    [refreshPreview],
  )

  useEffect(() => {
    loadAll()
  }, [loadAll])

  // A change made in the cart sheet while here (a plant taken out) changes the
  // review: read it again once the server has it. Not Buy now's: the cart isn't in it.
  const buying = buyNow !== null
  useEffect(() => {
    if (buying) return undefined
    let last = null
    return cart.subscribe(() => {
      const { status, ops, server } = cart.getState()
      if (status !== 'ready' || ops.length || !server) return
      if (last !== null && last !== server) refreshPreview(addressId).catch(() => {})
      last = server
    })
  }, [addressId, refreshPreview, buying])

  useEffect(() => {
    if (alert) alertRef.current?.focus()
  }, [alert])

  const back = buyNow ? { to: pagePath(buyNow.slug), label: 'Back to the plant' } : { to: '/', label: 'Back to the plants' }

  if (load.status !== 'ready') {
    return (
      <AccountPage title="Checkout" back={back}>
        {load.status === 'loading' ? (
          <Section title="Your order">
            <Skeleton lines={5} label="Loading your order…" />
          </Section>
        ) : (
          <LoadError error={load.error} onRetry={() => loadAll()} what="your order" />
        )}
      </AccountPage>
    )
  }

  const phone = contactStatus(profile, 'phone')
  const email = contactStatus(profile, 'email')
  // The contact to prove: the mobile, or for now the email while the shop
  // cannot send mobile codes (the server says which).
  const channel = preview.contact_channel === 'email' ? 'email' : 'phone'
  const contact = channel === 'email' ? email : phone
  // While an email will do, a mobile already proved counts too.
  const proved = contact.verified ? contact : channel === 'email' && phone.verified ? phone : null
  const nameMissing = !profile.name?.trim()
  const chosen = addresses.find((address) => address.id === addressId) ?? null
  const ready = preview.ready && chosen && !placing

  async function reloadProfile() {
    const me = await getProfile()
    setProfile(me)
    await refreshPreview(addressId)
    return me
  }

  async function chooseAddress(id) {
    setAddressId(id)
    setAlert(null)
    try {
      await refreshPreview(id)
    } catch (error) {
      setAlert(error.message)
    }
  }

  async function addAddress(draft) {
    const made = await createAddress(toPayload(draft))
    setAddresses(await listAddresses())
    setOpen((current) => ({ ...current, address: false }))
    await chooseAddress(made.id)
  }

  /** How many of Buy now's plant: kept in the address, so a reload keeps it too. */
  async function changeQuantity(by) {
    const next = { ...buyNow, quantity: stepQuantity(buyNow.quantity, by) }
    if (next.quantity === buyNow.quantity) return
    buyNowRef.current = next
    setBuyNow(next)
    window.history.replaceState(window.history.state, '', buyNowPath(next))
    setAlert(null)
    setPriceChange(null)
    try {
      await refreshPreview(addressId)
    } catch (error) {
      setAlert(error.message)
    }
  }

  async function place() {
    if (!ready) return
    setPlacing(true)
    setAlert(null)
    const key = attemptKey(session(), attemptFingerprint(preview, addressId))
    try {
      const order = await placeOrder({
        addressId,
        expectedTotal: preview.total_minor,
        idempotencyKey: key,
        note: note.trim(),
        buyNow,
      })
      forgetAttempt(session())
      // The server emptied the cart; show it. (Buy now leaves it as it was.)
      if (!buyNow) cart.refresh().catch(() => {})
      const to = afterPlacing(order)
      navigate(to, {
        replace: true,
        state: to.endsWith('/pay') ? null : { notice: `Order placed · ${order.number}` },
      })
    } catch (error) {
      await refused(placeRefusal(error))
      setPlacing(false)
    }
  }

  async function refused(refusal) {
    switch (refusal.kind) {
      case 'price_changed':
        setPriceChange({ before: preview, changed: changedPrices(preview, refusal.preview) })
        if (refusal.preview) setPreview(refusal.preview)
        setAlert(refusal.message)
        return
      case 'cart_problems':
        if (refusal.preview) setPreview(refusal.preview)
        setAlert(refusal.message)
        reviewRef.current?.scrollIntoView?.({ block: 'start' })
        return
      case 'cart_empty':
        setAlert('Your cart is empty now. Maybe it was ordered from another tab?')
        await refreshPreview(addressId).catch(() => {})
        cart.refresh().catch(() => {})
        return
      case 'name':
      case 'contact':
      case 'address':
        setOpen((current) => ({ ...current, [refusal.kind]: true }))
        setAlert(refusal.message)
        await refreshPreview(addressId).catch(() => {})
        return
      case 'address_gone':
        setAlert(refusal.message)
        setAddresses(await listAddresses().catch(() => addresses))
        await refreshPreview(null).catch(() => {})
        return
      default:
        setAlert(refusal.message)
    }
  }

  return (
    <AccountPage title="Checkout" lede="Check the details, then place your order." back={back}>
      {/* 1. Who to ring */}
      {(nameMissing || open.name) && (
        <Section id="checkout-name" title="Your name" description="So the courier knows who the plants are for.">
          <NameForm
            onSaved={async (name) => {
              await updateProfile({ name })
              setOpen((current) => ({ ...current, name: false }))
              await reloadProfile()
            }}
          />
        </Section>
      )}

      <Section
        id="checkout-contact"
        title={channel === 'email' ? 'Email' : 'Mobile number'}
        description={
          channel === 'email'
            ? 'We send your order updates here, so it is checked with a code. The courier rings the phone on your delivery address.'
            : 'The courier rings this number on the day, so it is checked with a code.'
        }
      >
        {proved ? (
          <p className="acct-value__text">
            {proved.shown} <span className="acct-badge acct-badge--ok">Verified</span>
          </p>
        ) : open.contact ? (
          <VerifyFlow
            channel={channel}
            current={null}
            initial={verifyPrefill(contact, channel)}
            onCancel={() => setOpen((current) => ({ ...current, contact: false }))}
            onVerified={async () => {
              setOpen((current) => ({ ...current, contact: false }))
              setAlert(null)
              await reloadProfile().catch(() => {})
            }}
          />
        ) : (
          <div className="acct-actions">
            <button
              type="button"
              className="acct-button acct-button--primary"
              onClick={() => setOpen((current) => ({ ...current, contact: true }))}
            >
              {contact.value
                ? `Verify ${contact.shown}`
                : channel === 'email'
                  ? 'Add your email'
                  : 'Add your mobile number'}
            </button>
          </div>
        )}
      </Section>

      {/* 2. Where to bring them */}
      <Section id="checkout-address" title="Delivery address">
        {addresses.length > 0 && (
          <fieldset className="ord-addresses">
            <legend className="visually-hidden">Choose a delivery address</legend>
            {addresses.map((address) => (
              <label key={address.id} className={`ord-address${address.id === addressId ? ' is-chosen' : ''}`}>
                <input
                  type="radio"
                  name="checkout-address"
                  value={address.id}
                  checked={address.id === addressId}
                  onChange={() => chooseAddress(address.id)}
                  disabled={placing}
                />
                <span className="ord-address__body">
                  <span className="ord-address__name">
                    {address.recipient_name} · {formatPhone(address.recipient_phone)}
                    {address === defaultAddress(addresses) && <span className="acct-badge">Default</span>}
                  </span>
                  {addressLines(address).map((line) => (
                    <span key={line} className="ord-address__line">
                      {line}
                    </span>
                  ))}
                </span>
              </label>
            ))}
          </fieldset>
        )}
        {open.address ? (
          <div className="ord-inline-form">
            <AddressForm
              // Filled in from the profile, so a mobile verified a moment ago is in it.
              key={profile.phone ?? 'no-phone'}
              initial={emptyDraft(profile)}
              submitLabel="Save and use this address"
              onCancel={addresses.length ? () => setOpen((current) => ({ ...current, address: false })) : null}
              cancelTo="/"
              onSubmit={addAddress}
            />
          </div>
        ) : (
          canAddAddress(addresses.length) && (
            <div className="acct-actions">
              <button
                type="button"
                className="acct-button acct-button--quiet"
                onClick={() => setOpen((current) => ({ ...current, address: true }))}
              >
                Add a new address
              </button>
            </div>
          )
        )}
      </Section>

      {/* 3. What is in it */}
      <section className="acct-section" aria-labelledby="checkout-review-title" ref={reviewRef}>
        <div className="ord-section-head">
          <h2 id="checkout-review-title" className="acct-section__title">
            Your order
          </h2>
          {!buyNow && (
            <button type="button" className="acct-link-button" onClick={() => cart.open()}>
              Edit cart
            </button>
          )}
        </div>
        {preview.lines.length === 0 ? (
          <p className="acct-hint">Your cart is empty. Add some plants, then come back here.</p>
        ) : (
          <>
            <Lines lines={preview.lines} currency={preview.currency} />
            {buyNow && (
              <Quantity value={buyNow.quantity} onStep={changeQuantity} disabled={placing} />
            )}
            <Totals
              subtotal={preview.subtotal_minor}
              delivery={preview.delivery_fee_minor}
              total={preview.total_minor}
              currency={preview.currency}
            />
          </>
        )}
        <NoteField value={note} onChange={setNote} disabled={placing} />
      </section>

      <div className="ord-place">
        {alert && (
          <div ref={alertRef} className="ord-alert" role="alert" tabIndex={-1}>
            <p>{alert}</p>
            {priceChange && priceChange.changed.length > 0 && (
              <ul>
                {priceChange.changed.map((line) => (
                  <li key={line.variant_id}>
                    {line.plant_name}: now {money(line.unit_price_minor, preview.currency)}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        <BlockersLine blockers={preview.blockers} chosen={chosen} buying={Boolean(buyNow)} />
        <button type="button" className="acct-button acct-button--primary ord-place__button" disabled={!ready} onClick={place}>
          {placing
            ? 'Placing your order…'
            : priceChange
              ? `Place order at ${money(preview.total_minor, preview.currency)}`
              : `Place order · ${money(preview.total_minor, preview.currency)}`}
        </button>
        <p className="acct-hint ord-place__hint">
          {placeHint(preview.payment_mode)}
        </p>
      </div>
    </AccountPage>
  )
}

const BLOCKER_WORDS = {
  name_required: 'add your name',
  phone_required: 'verify your mobile number',
  email_required: 'verify your email',
  address_required: 'add a delivery address',
  cart_empty: 'add some plants',
  cart_problems: 'sort out the plants marked above (Edit cart)',
}

/** What is left to do, in one line, while "Place order" waits. */
function BlockersLine({ blockers, chosen, buying }) {
  const words = buying ? { ...BLOCKER_WORDS, cart_problems: 'choose fewer, or another plant' } : BLOCKER_WORDS
  const left = blockers.map((blocker) => words[blocker]).filter(Boolean)
  if (!chosen && !blockers.includes('address_required')) left.push(BLOCKER_WORDS.address_required)
  if (!left.length) return null
  return <p className="acct-hint ord-place__left">To place your order, {left.join(', then ')}.</p>
}

/** How many of Buy now's plant, one more or one fewer at a time. */
function Quantity({ value, onStep, disabled }) {
  const id = useId()
  return (
    <div className="buy-qty" role="group" aria-labelledby={id}>
      <span id={id} className="buy-qty__label">
        How many
      </span>
      <span className="buy-qty__stepper">
        <button type="button" aria-label="One fewer" onClick={() => onStep(-1)} disabled={disabled || value <= 1}>
          −
        </button>
        <output aria-live="polite">{value}</output>
        <button type="button" aria-label="One more" onClick={() => onStep(1)} disabled={disabled || value >= MAX_QTY}>
          +
        </button>
      </span>
    </div>
  )
}

function NameForm({ onSaved }) {
  const id = useId()
  const [text, setText] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  async function submit(event) {
    event.preventDefault()
    const { value, error: problem } = validateName(text)
    if (problem) {
      setError(problem)
      return
    }
    setBusy(true)
    setError(null)
    try {
      await onSaved(value)
    } catch (failure) {
      setError(failure.message)
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} noValidate>
      <label className="acct-label" htmlFor={id}>
        Name
      </label>
      <input
        id={id}
        className="acct-input"
        autoComplete="name"
        maxLength={NAME_MAX}
        value={text}
        onChange={(event) => setText(event.target.value)}
        disabled={busy}
        aria-invalid={error ? true : undefined}
        aria-describedby={`${id}-error`}
      />
      <p id={`${id}-error`} className="acct-field-error" aria-live="polite">
        {error}
      </p>
      <div className="acct-actions">
        <button type="submit" className="acct-button acct-button--primary" disabled={busy}>
          {busy ? 'Saving…' : 'Save name'}
        </button>
      </div>
    </form>
  )
}

function NoteField({ value, onChange, disabled }) {
  const id = useId()
  return (
    <div className="ord-note">
      <label className="acct-label" htmlFor={id}>
        Note for the shop <span className="acct-optional">(optional)</span>
      </label>
      <textarea
        id={id}
        className="acct-input ord-note__input"
        rows={3}
        maxLength={NOTE_MAX}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
        aria-describedby={`${id}-count`}
        placeholder="A gift? A time that suits you?"
      />
      <p id={`${id}-count`} className="acct-hint">
        {value.length}/{NOTE_MAX}
      </p>
    </div>
  )
}

/** What happens after "Place order", by how the shop takes payment. */
function placeHint(mode) {
  if (mode === 'payu') return 'Next: you pay on PayU’s secure page, by UPI, card or netbanking.'
  if (mode === 'razorpay') return 'Next: you pay in Razorpay’s secure window.'
  if (mode === 'simulated') return 'Next: a test payment page. No real money moves.'
  return 'Nothing is charged now. We’ll confirm your order and the delivery charges, then collect the payment.'
}
