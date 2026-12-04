import { useState } from 'react'
import { Link } from 'react-router-dom'
import { imageSrc } from '../../lib/api.js'
import { STAGE_LABEL, buttonLabel, formatPhone, formatRupees, indiaTime, isUnseen, stageOf, stageTrack } from './board.js'

// A card shows this many plants; the rest are counted.
const CARD_LINES = 3

/** A plant's photo, or a plain square when there is none or it won't load. */
export function Photo({ url, size = 44 }) {
  const [broken, setBroken] = useState(false)
  if (!url || broken) return <span className="ord-line__photo" aria-hidden="true" />
  return (
    <img
      className="ord-line__photo"
      src={imageSrc(url)}
      alt=""
      loading="lazy"
      width={size}
      height={size}
      onError={() => setBroken(true)}
    />
  )
}

/** Paid — Noted — At nursery — Out from nursery — Delivered, with the order's place on it. */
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

/** The same five stages as a slim bar, for a card: the stage's name sits beside it. */
function StageBar({ stage }) {
  if (stage === 'cancelled' || stage === 'awaiting') return null
  const steps = stageTrack(stage)
  const at = steps.findIndex((step) => step.state === 'current')
  return (
    <span className="ord-bar" role="img" aria-label={`Stage ${at + 1} of ${steps.length}`}>
      {steps.map((step) => (
        <span key={step.key} className={`ord-bar__seg is-${step.state}`} />
      ))}
    </span>
  )
}

/**
 * The one thing to do next: the stage button, and, when a refund is due, a flag
 * and the way to the Payments page beside it. An order paid twice still has its
 * button: it is a real order to send, only the second payment goes back.
 * Nothing once delivered, or cancelled without a refund due.
 */
export function NextAction({ order, onAsk, small = false }) {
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
        <button
          type="button"
          className={`btn btn--primary ord-next__button${small ? ' btn--small' : ''}`}
          onClick={() => onAsk(order, order.shop_next)}
        >
          {label}
        </button>
      )}
    </div>
  )
}

/** Undo a press: one step back, asked first. None for a paid order (nothing to undo). */
export function BackStep({ order, onAsk }) {
  if (!order.shop_back) return null
  return (
    <button type="button" className="btn btn--ghost btn--small" onClick={() => onAsk(order, order.shop_back, { back: true })}>
      ↩ Back to {stageOf(order.shop_back)}
    </button>
  )
}

/**
 * One order in a list. The number is the button that opens it; its hit area
 * covers the whole card, under the stage button and the Payments link.
 *
 * While `selecting`, a tap anywhere on the card ticks it instead, and the stage
 * button steps aside for the bar at the bottom.
 */
export default function OrderCard({ order, onOpen, onAsk, selecting = false, selected = false, onToggle }) {
  const unseen = isUnseen(order)
  const shown = order.lines.slice(0, CARD_LINES)
  const more = order.lines.length - shown.length
  return (
    <article className={`ord-card${unseen ? ' is-unseen' : ''}${selected ? ' is-selected' : ''}`}>
      <header className="ord-card__head">
        {selecting && (
          <input
            type="checkbox"
            className="ord-card__check"
            checked={selected}
            onChange={() => onToggle(order)}
            aria-label={`Select ${order.number}`}
          />
        )}
        {unseen && <span className="ord-dot" aria-label="Unseen" />}
        <button
          type="button"
          className="ord-card__open"
          onClick={() => (selecting ? onToggle(order) : onOpen(order))}
          tabIndex={selecting ? -1 : undefined}
        >
          {order.number}
        </button>
        <time className="ord-card__time" dateTime={order.placed_at}>
          {indiaTime(order.placed_at)}
        </time>
        <span className="ord-card__total">{formatRupees(order.total_minor)}</span>
      </header>

      <p className="ord-card__who">
        {order.contact_name} · {formatPhone(order.contact_phone)}
        <span className="ord-card__where">
          {' '}
          · {order.city} {order.pincode}
        </span>
      </p>

      <ul className="ord-lines">
        {shown.map((line, index) => (
          <li key={index} className="ord-line">
            <Photo url={line.image_url} size={36} />
            <span className="ord-line__name">
              {line.plant_name}
              {line.variant_label && <span className="ord-line__size"> · {line.variant_label}</span>}
            </span>
            <span className="ord-line__qty">×{line.quantity}</span>
          </li>
        ))}
      </ul>
      {more > 0 && <p className="ord-line__more">+{more} more</p>}

      <footer className="ord-card__foot">
        <div className="ord-card__state">
          <span className={`ord-stage is-${order.stage}`}>{STAGE_LABEL[order.stage] ?? order.stage}</span>
          <StageBar stage={order.stage} />
          {order.payment_status === 'due' && order.stage !== 'cancelled' && (
            <span className="ord-flag">Payment to collect</span>
          )}
        </div>
        {!selecting && <NextAction order={order} onAsk={onAsk} small />}
      </footer>
    </article>
  )
}
