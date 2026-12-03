import { Link } from 'react-router-dom'
import { imageSrc } from '../../lib/api.js'
import { STAGE_LABEL, buttonLabel, formatPhone, formatRupees, indiaTime, stageTrack } from './board.js'

/** Paid — Sent to hub — Delivered, with the order's place on it. */
export function StageTrack({ stage }) {
  if (stage === 'cancelled' || stage === 'awaiting') return null
  return (
    <ol className="ord-track" aria-label="Stage">
      {stageTrack(stage).map((step) => (
        <li key={step.key} className={`ord-track__step is-${step.state}`} aria-current={step.state === 'current' ? 'step' : undefined}>
          {step.label}
        </li>
      ))}
    </ol>
  )
}

/**
 * The one thing to do next: the stage button, and, when a refund is due, a flag
 * and the way to the Payments page beside it. An order paid twice still has its
 * button: it is a real order to send, only the second payment goes back.
 * Nothing once delivered, or cancelled without a refund due.
 */
export function NextAction({ order, onAsk }) {
  const label = buttonLabel(order.shop_next)
  if (!label && !order.refund_due) return null
  return (
    <div className="ord-next">
      {order.refund_due && (
        <>
          <span className="ord-flag ord-flag--refund">Refund due</span>
          <Link className="ord-next__link" to="/admin/payments">
            Open in Payments
          </Link>
        </>
      )}
      {label && (
        <button type="button" className="btn btn--primary ord-next__button" onClick={() => onAsk(order, order.shop_next)}>
          {label}
        </button>
      )}
    </div>
  )
}

/**
 * One order in a list. The number is the button that opens it; its hit area
 * covers the whole card, under the stage button and the Payments link.
 */
export default function OrderCard({ order, onOpen, onAsk }) {
  const unseen = !order.seen_at && order.stage !== 'awaiting' && order.stage !== 'cancelled' && order.stage !== 'delivered'
  return (
    <article className={`ord-card${unseen ? ' is-unseen' : ''}`}>
      <header className="ord-card__head">
        {unseen && <span className="ord-dot" aria-label="Unseen" />}
        <time className="ord-card__time" dateTime={order.placed_at}>
          {indiaTime(order.placed_at)}
        </time>
        <button type="button" className="ord-card__open" onClick={() => onOpen(order)}>
          {order.number}
        </button>
        <span className="ord-card__total">{formatRupees(order.total_minor)}</span>
      </header>

      <p className="ord-card__who">
        {order.contact_name} · {formatPhone(order.contact_phone)}
      </p>
      <p className="ord-card__where">
        {order.city} {order.pincode}
      </p>

      <ul className="ord-lines">
        {order.lines.map((line, index) => (
          <li key={index} className="ord-line">
            {line.image_url ? (
              <img className="ord-line__photo" src={imageSrc(line.image_url)} alt="" loading="lazy" width="44" height="44" />
            ) : (
              <span className="ord-line__photo" aria-hidden="true" />
            )}
            <span className="ord-line__name">
              {line.plant_name}
              {line.variant_label && <span className="ord-line__size"> · {line.variant_label}</span>}
            </span>
            <span className="ord-line__qty">×{line.quantity}</span>
          </li>
        ))}
      </ul>

      <div className="ord-card__stage">
        <span className={`ord-stage is-${order.stage}`}>{STAGE_LABEL[order.stage] ?? order.stage}</span>
        {order.payment_status === 'due' && order.stage !== 'cancelled' && (
          <span className="ord-flag">Payment to collect</span>
        )}
      </div>
      <StageTrack stage={order.stage} />
      <NextAction order={order} onAsk={onAsk} />
    </article>
  )
}
