import { useCallback, useEffect, useId, useState } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { cancelOrder, downloadInvoice, getOrder } from '../account/accountApi.js'
import { formatPhone } from '../account/model/address.js'
import ConfirmDialog from '../account/pages/parts/ConfirmDialog.jsx'
import { AccountPage, LoadError, Section, Skeleton } from '../account/pages/parts/Layout.jsx'
import { usePageTitle, useResource } from '../account/pages/parts/hooks.js'
import { whatsappLink } from '../lib/commerce.js'
import { useContact } from '../lib/contactStore.js'
import RatePlant, { useRatings } from '../reviews/RatePlant.jsx'
import { Lines, Totals } from './parts.jsx'
import {
  eventWords,
  formatIST,
  helpMessage,
  orderHeadline,
  orderPaymentWords,
  progressSteps,
  returnNotice,
  STILL_NO_WORD,
  statusWords,
  waitingForPayment,
} from './model.js'

import { PAYU_WATCH_EVERY_MS, PAYU_WATCH_LOOKS, clearPayuLeft, payuLeftAt } from './payu.js'

/**
 * /orders/:id — one order: its number and when it was placed (in India), where it
 * has got to, the plants, the address, the totals and how it is paid for, and
 * what can still be done: pay, cancel, or ask the shop on WhatsApp.
 */
export default function OrderPage() {
  const { id } = useParams()
  const location = useLocation()
  const order = useResource(useCallback(() => getOrder(id), [id]))
  const [notice, setNotice] = useState(location.state?.notice ?? null)
  const [search, setSearch] = useSearchParams()
  const [cancelling, setCancelling] = useState(false)
  usePageTitle(order.data ? `Order ${order.data.number}` : 'Your order')
  useContact()

  // The notice belongs to the arrival ("Order placed"), not to a reload.
  useEffect(() => {
    if (location.state?.notice) window.history.replaceState({ ...window.history.state, usr: null }, '')
  }, [location.state])

  // Back from PayU's page (?from=payment): say how it went, from the order as the
  // server has it now, then drop the marker so a reload doesn't say it again.
  // Pressing Back or refreshing after Pay was clicked is the same wait: the
  // browser remembers that they left for PayU, and each look asks PayU.
  const backFromPayment = search.get('from') === 'payment'
  const [watching, setWatching] = useState(false)
  useEffect(() => {
    if (!backFromPayment || !order.data) return
    setNotice(returnNotice(order.data))
    setWatching(waitingForPayment(order.data))
    setSearch({}, { replace: true })
  }, [backFromPayment, order.data, setSearch])
  useEffect(() => {
    if (!order.data || payuLeftAt(id) == null) return
    if (!waitingForPayment(order.data)) {
      clearPayuLeft(id)
      return
    }
    setWatching(true)
  }, [order.data, id])

  // Back from PayU with no word yet (a UPI payment still going through, say):
  // look again every few seconds for a while, so the customer sees it land
  // instead of paying a second time. The server asks PayU on each look.
  const ratings = useRatings(order.data?.status === 'delivered')
  const reload = order.reload
  useEffect(() => {
    if (!watching) return
    let looks = 0
    const timer = setInterval(() => {
      looks += 1
      if (looks > PAYU_WATCH_LOOKS) {
        // Drop the flag or the next order payload starts this wait again,
        // and Pay stays hidden. "Pay now" comes back, so say plainly not to
        // pay twice if the money has already gone.
        clearPayuLeft(id)
        setWatching(false)
        setNotice(STILL_NO_WORD)
      } else reload({ quiet: true })
    }, PAYU_WATCH_EVERY_MS)
    return () => clearInterval(timer)
  }, [watching, reload, id])
  useEffect(() => {
    if (!watching || !order.data || waitingForPayment(order.data)) return
    setWatching(false)
    setNotice(returnNotice(order.data))
  }, [watching, order.data])

  const back = { to: '/orders', label: 'Your orders' }

  if (order.status !== 'ready') {
    return (
      <AccountPage title="Your order" back={back}>
        {order.status === 'loading' ? (
          <Skeleton lines={6} label="Loading your order…" />
        ) : order.error?.status === 404 ? (
          <div className="acct-empty">
            <p className="acct-empty__title">Order not found</p>
            <p className="acct-hint">It may belong to another account.</p>
            <Link className="acct-button acct-button--primary" to="/orders">
              Your orders
            </Link>
          </div>
        ) : (
          <LoadError error={order.error} onRetry={order.reload} what="your order" />
        )}
      </AccountPage>
    )
  }

  const o = order.data
  const help = whatsappLink(helpMessage(o))

  return (
    <AccountPage title={`Order ${o.number}`} lede={`Placed ${formatIST(o.placed_at)}`} back={back}>
      {notice && (
        <div className="ord-banner" role="status">
          <p>{notice}</p>
          <button type="button" className="acct-notice__close" aria-label="Dismiss" onClick={() => setNotice(null)}>
            ×
          </button>
        </div>
      )}

      <p className="ord-headline">
        <span className={`ord-status ord-status--${o.status}`}>{statusWords(o.status)}</span> {orderHeadline(o)}
      </p>
      {o.status === 'cancelled' && o.cancel_reason && <p className="acct-hint">Reason: {o.cancel_reason}</p>}

      {(o.can_pay || o.can_cancel || o.can_invoice) && (
        <div className="acct-actions">
          {o.can_invoice && <InvoiceButton order={o} />}
          {o.can_pay && watching && (
            <p className="acct-hint ord-checking" role="status">
              Checking with PayU…
            </p>
          )}
          {o.can_pay && !watching && (
            <Link className="acct-button acct-button--primary" to={`/orders/${o.public_id}/pay`}>
              Pay now
            </Link>
          )}
          {o.can_cancel && (
            <button type="button" className="acct-button acct-button--danger-quiet" onClick={() => setCancelling(true)}>
              Cancel order
            </button>
          )}
        </div>
      )}

      {o.status !== 'cancelled' && o.status !== 'awaiting_payment' && <Steps order={o} />}

      <Section title="Plants">
        <Lines
          lines={o.items}
          currency={o.currency}
          extra={(line, index) =>
            // Two sizes of a plant are one plant to rate.
            o.items.findIndex((item) => item.plant_slug === line.plant_slug) === index && (
              <RatePlant
                orderId={o.public_id}
                slug={line.plant_slug}
                name={line.plant_name}
                rating={ratings[line.plant_slug]}
              />
            )
          }
        />
        <Totals
          subtotal={o.subtotal_minor}
          delivery={o.delivery_fee_minor}
          total={o.total_minor}
          currency={o.currency}
          // Paid, or paying online: nothing more to add for delivery, so none is free.
          freeDelivery={o.payment_status !== 'due'}
        />
        <p className="ord-payment">
          Payment: <strong>{orderPaymentWords(o)}</strong>
          {o.paid_at && ` · ${formatIST(o.paid_at)}`}
        </p>
      </Section>

      <Section title="Delivering to">
        <address className="acct-card__body ord-address-block">
          <span className="acct-card__name">{o.recipient_name}</span>
          {o.recipient_phone && <span>{formatPhone(o.recipient_phone)}</span>}
          {[o.line1, o.line2, o.landmark && `Landmark: ${o.landmark}`, [o.city, o.state].filter(Boolean).join(', '), o.pincode]
            .filter(Boolean)
            .map((line) => (
              <span key={line}>{line}</span>
            ))}
        </address>
        {o.customer_note && <p className="acct-hint">Your note: {o.customer_note}</p>}
      </Section>

      <Section title="History">
        <ol className="ord-history">
          {o.events.map((event, index) => (
            <li key={`${event.at}-${index}`}>
              <span className="ord-history__what">{eventWords(event, o.events[index - 1] ?? null)}</span>
              <span className="ord-history__when">{formatIST(event.at)}</span>
              {/* The shop's own lines restate the step; a cancellation's reason doesn't. */}
              {event.status === 'cancelled' && event.note && <span className="ord-history__note">{event.note}</span>}
            </li>
          ))}
        </ol>
      </Section>

      {help && (
        <p className="ord-help">
          Need help?{' '}
          <a href={help} target="_blank" rel="noreferrer">
            WhatsApp us about {o.number}
          </a>
        </p>
      )}

      {cancelling && (
        <CancelDialog
          order={o}
          onClose={() => setCancelling(false)}
          onCancelled={(after) => {
            order.setData(after)
            setNotice(`Order ${after.number} cancelled.`)
          }}
        />
      )}
    </AccountPage>
  )
}

/**
 * "Download invoice": the PDF of a paid order, saved with its own name. While
 * it is being made the button says so; a failure is said beside it.
 */
function InvoiceButton({ order }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function download() {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      await downloadInvoice(order.public_id, order.number)
    } catch (err) {
      setError(err.message || 'The invoice could not be downloaded. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <button type="button" className="acct-button acct-button--primary" onClick={download} disabled={busy}>
        {busy ? 'Preparing…' : 'Download invoice'}
      </button>
      {error && (
        <p className="acct-field-error ord-invoice-error" role="alert">
          {error}
        </p>
      )}
    </>
  )
}

function Steps({ order }) {
  return (
    <ol className="ord-steps" aria-label="Where your order has got to">
      {progressSteps(order).map((step) => (
        <li
          key={step.key}
          className={`ord-step${step.done ? ' is-done' : ''}${step.current ? ' is-current' : ''}`}
          aria-current={step.current ? 'step' : undefined}
        >
          <span className="ord-step__dot" aria-hidden="true" />
          <span className="ord-step__label">{step.label}</span>
          {step.at && <span className="ord-step__when">{formatIST(step.at)}</span>}
          {!step.done && <span className="visually-hidden">(not yet)</span>}
        </li>
      ))}
    </ol>
  )
}

function CancelDialog({ order, onClose, onCancelled }) {
  const id = useId()
  const [reason, setReason] = useState('')
  return (
    <ConfirmDialog
      title={`Cancel order ${order.number}?`}
      confirmLabel="Cancel order"
      busyLabel="Cancelling…"
      cancelLabel="Keep it"
      danger
      onClose={onClose}
      onConfirm={async () => onCancelled(await cancelOrder(order.public_id, reason.trim()))}
    >
      <p>The shop won’t send it. This can’t be undone.</p>
      <label className="acct-label" htmlFor={id}>
        Why? <span className="acct-optional">(optional)</span>
      </label>
      <input
        id={id}
        className="acct-input"
        maxLength={500}
        value={reason}
        onChange={(event) => setReason(event.target.value)}
      />
    </ConfirmDialog>
  )
}
