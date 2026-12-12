import { useEffect, useRef, useState } from 'react'
import { downloadOrderInvoice } from '../../lib/api.js'
import {
  ACTOR_LABEL,
  STAGE_LABEL,
  addressLines,
  eventText,
  formatPhone,
  formatRupees,
  indiaWhen,
  isUnseen,
  reviewMessage,
  telLink,
  whatsappLink,
} from './board.js'
import { BackStep, NextAction, Photo, StageTrack } from './OrderCard.jsx'
import RefundForm from './RefundForm.jsx'

const PROVIDER = { payu: 'PayU', razorpay: 'Razorpay', simulated: 'Test', manual: 'Collected by the shop' }
const ATTEMPT = { created: 'Started', succeeded: 'Paid', failed: 'Failed' }
const PAYMENT_STATUS = {
  paid: 'Paid',
  due: 'Payment to collect',
  pending: 'Waiting for payment',
  failed: 'Payment failed',
  refunded: 'Refunded',
}
const VIA = {
  return: 'PayU sent the customer back',
  webhook: 'PayU’s notice',
  check: 'Asked PayU',
  browser: 'Browser',
  test: 'Test page',
  shop: 'The shop',
}

function Row({ label, children }) {
  if (children == null || children === '') return null
  return (
    <div className="ord-facts__row">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  )
}

/**
 * Everything about one order, over the list (which stays where it was
 * underneath, so Back lands on the same day and the same scroll).
 *
 * Never shown: row ids, card details, PayU's stored message, the email retry
 * (that is the Payments page's).
 */
export default function OrderDetail({ order, error, message, onUndo, onBack, onAsk, onRefund }) {
  const back = useRef(null)
  const [invoice, setInvoice] = useState({ busy: false, error: '' })

  async function downloadInvoice() {
    if (invoice.busy) return
    setInvoice({ busy: true, error: '' })
    try {
      await downloadOrderInvoice(order.public_id, order.number)
      setInvoice({ busy: false, error: '' })
    } catch (err) {
      setInvoice({ busy: false, error: err.message || 'The invoice could not be downloaded.' })
    }
  }

  useEffect(() => {
    back.current?.focus()
  }, [])

  if (!order) {
    return (
      <div className="ord-detail" role="dialog" aria-modal="true" aria-label="Order">
        <div className="ord-detail__inner">
          <button type="button" className="admin__back ord-detail__back" onClick={onBack} ref={back}>
            ← Back to orders
          </button>
          {error ? (
            <p className="form__error" role="alert">
              {error}
            </p>
          ) : (
            <div className="admin-loading">Loading the order…</div>
          )}
        </div>
      </div>
    )
  }

  const whatsapp = whatsappLink(order)
  const askForReview =
    order.stage === 'delivered' && whatsappLink(order, reviewMessage(order, window.location.origin))

  return (
    <div className="ord-detail" role="dialog" aria-modal="true" aria-labelledby="ord-detail-title">
      <div className="ord-detail__inner">
        <button type="button" className="admin__back ord-detail__back" onClick={onBack} ref={back}>
          ← Back to orders
        </button>

        <header className="ord-detail__head">
          <h1 id="ord-detail-title">{order.number}</h1>
          <p className="admin__sub">
            {isUnseen(order) ? 'Not noted yet' : STAGE_LABEL[order.stage] ?? order.stage} · {indiaWhen(order.placed_at)}
          </p>
        </header>

        {message && (
          <div className="ord-message" role="status">
            <p>
              {message}
              {onUndo && (
                <button type="button" className="ord-linkbtn ord-message__undo" onClick={onUndo}>
                  Undo
                </button>
              )}
            </p>
          </div>
        )}

        <section className="ord-section">
          <StageTrack stage={order.stage} />
          <NextAction order={order} onAsk={onAsk} />
          <div className="ord-detail__tools">
            <BackStep order={order} onAsk={onAsk} />
            <a className="btn btn--ghost btn--small" href={`/admin/orders/${encodeURIComponent(order.public_id)}/slip`} target="_blank" rel="noopener">
              Print slip
            </a>
            {order.can_invoice && (
              <button type="button" className="btn btn--ghost btn--small" onClick={downloadInvoice} disabled={invoice.busy}>
                {invoice.busy ? 'Preparing…' : 'Invoice'}
              </button>
            )}
          </div>
          {invoice.error && (
            <p className="form__error" role="alert">
              {invoice.error}
            </p>
          )}
        </section>

        <section className="ord-section" aria-labelledby="ord-contact">
          <h2 id="ord-contact">Customer</h2>
          <p className="ord-detail__name">{order.contact_name}</p>
          <p className="ord-contact">
            <span>{formatPhone(order.contact_phone)}</span>
            <a className="btn btn--ghost btn--small" href={telLink(order.contact_phone)}>
              Call
            </a>
            {whatsapp && (
              <a className="btn btn--ghost btn--small" href={whatsapp} target="_blank" rel="noopener noreferrer">
                WhatsApp
              </a>
            )}
          </p>
          {askForReview && (
            <p>
              <a className="btn btn--ghost btn--small" href={askForReview} target="_blank" rel="noopener noreferrer">
                Ask for a review on WhatsApp
              </a>
            </p>
          )}
          {order.contact_email && <p className="ord-detail__email">{order.contact_email}</p>}
          {order.account_deleted && <p className="admin__hint">The customer has since deleted their account.</p>}
        </section>

        <section className="ord-section" aria-labelledby="ord-address">
          <h2 id="ord-address">Deliver to</h2>
          <address className="ord-address">
            <strong>{order.recipient_name}</strong>
            {addressLines(order).map((line, index) => (
              <span key={index}>{line}</span>
            ))}
            <span>
              {formatPhone(order.recipient_phone)}{' '}
              <a className="ord-inline-link" href={telLink(order.recipient_phone)}>
                Call
              </a>
            </span>
          </address>
          {order.customer_note && (
            <blockquote className="ord-note">
              <span className="ord-note__label">Customer’s note</span>
              {order.customer_note}
            </blockquote>
          )}
        </section>

        <section className="ord-section" aria-labelledby="ord-plants">
          <h2 id="ord-plants">Plants</h2>
          <ul className="ord-items">
            {order.items.map((item, index) => (
              <li key={index} className="ord-item">
                <Photo url={item.image_url} />
                <span className="ord-item__name">
                  {item.plant_name}
                  {item.variant_label && <span className="ord-line__size"> · {item.variant_label}</span>}
                  <span className="ord-item__each">
                    {formatRupees(item.unit_price_minor)} ×{item.quantity}
                  </span>
                </span>
                <span className="ord-item__total">{formatRupees(item.line_total_minor)}</span>
              </li>
            ))}
          </ul>
          <dl className="ord-sums">
            <div>
              <dt>Delivery</dt>
              <dd>{order.delivery_fee_minor ? formatRupees(order.delivery_fee_minor) : 'Free'}</dd>
            </div>
            <div className="ord-sums__total">
              <dt>Total</dt>
              <dd>{formatRupees(order.total_minor)}</dd>
            </div>
          </dl>
        </section>

        <section className="ord-section" aria-labelledby="ord-payment">
          <h2 id="ord-payment">Payment</h2>
          <p>
            <span className={`ord-flag${order.payment_status === 'paid' ? ' ord-flag--ok' : ''}`}>
              {PAYMENT_STATUS[order.payment_status] ?? order.payment_status}
            </span>
            {order.refund_due && <span className="ord-flag ord-flag--refund">Refund due</span>}
            {order.paid_at && <span className="admin__hint"> · {indiaWhen(order.paid_at)}</span>}
          </p>
          {order.payments.map((payment, index) => (
            <dl key={payment.provider_order_id ?? index} className="ord-facts">
              <Row label="How">{PROVIDER[payment.provider] ?? payment.provider}</Row>
              <Row label="Status">
                {ATTEMPT[payment.status] ?? payment.status}
                {payment.refund_due ? ' · Refund due' : ''}
              </Row>
              <Row label="Amount">{formatRupees(payment.amount_minor)}</Row>
              <Row label="Txn id">{payment.provider_order_id}</Row>
              <Row label="PayU payment id">{payment.provider_payment_id}</Row>
              <Row label="Bank ref">{payment.bank_ref}</Row>
              <Row label="Method">{payment.method}</Row>
              <Row label="Confirmed by">{payment.confirmed_via ? VIA[payment.confirmed_via] ?? payment.confirmed_via : null}</Row>
              <Row label="Paid at">{payment.paid_at ? indiaWhen(payment.paid_at) : null}</Row>
              <Row label="Why it failed">{payment.status === 'failed' ? payment.failure_reason : null}</Row>
            </dl>
          ))}
          {order.refunds?.length > 0 && (
            <>
              <h3 className="ord-section__sub">Refunded</h3>
              {order.refunds.map((given) => (
                <dl key={given.reference} className="ord-facts">
                  <Row label="Amount">{formatRupees(given.amount_minor)}</Row>
                  <Row label="Reference">{given.reference}</Row>
                  <Row label="When">{indiaWhen(given.at)}</Row>
                  <Row label="Note">{given.note}</Row>
                </dl>
              ))}
              {order.refunded_minor < order.paid_minor && (
                <p className="admin__hint">
                  {formatRupees(order.paid_minor - order.refunded_minor)} of{' '}
                  {formatRupees(order.paid_minor)} is still out.
                </p>
              )}
            </>
          )}
          {order.can_mark_paid && (
            <button type="button" className="btn btn--ghost" onClick={() => onAsk(order, 'paid')}>
              Mark paid
            </button>
          )}
          {order.can_refund && onRefund && <RefundForm order={order} onRefund={onRefund} />}
        </section>

        <section className="ord-section" aria-labelledby="ord-history">
          <h2 id="ord-history">History</h2>
          <ol className="ord-history">
            {order.events.map((event, index) => (
              <li key={index}>
                <time dateTime={event.at}>{indiaWhen(event.at)}</time>
                <span className="ord-history__what">
                  {eventText(event)}
                  {event.note && <span className="ord-history__note"> — {event.note}</span>}
                </span>
                <span className="ord-history__who">{ACTOR_LABEL[event.actor] ?? event.actor}</span>
              </li>
            ))}
          </ol>
          {order.cancel_reason && order.stage === 'cancelled' && (
            <p className="admin__hint">Cancelled: {order.cancel_reason}</p>
          )}
        </section>

        {order.can_cancel && (
          <section className="ord-section ord-section--end">
            <button type="button" className="btn btn--danger" onClick={() => onAsk(order, 'cancelled')}>
              Cancel order
            </button>
          </section>
        )}
      </div>
    </div>
  )
}
