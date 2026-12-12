import { imageSrc } from '../lib/api.js'
import { money } from './model.js'

/**
 * The pieces the checkout and order pages share: the plants as lines, and the
 * totals under them.
 */

/**
 * The plants, each with its photo, name and size, how many at what price, and
 * (on the review page) what is wrong with it. Works for a preview's lines and an
 * order's items, which name their fields the same way. `extra(line)` draws more
 * under a plant ("Rate this plant", on a delivered order).
 */
export function Lines({ lines, currency = 'INR', extra = null }) {
  return (
    <ul className="ord-lines">
      {lines.map((line, index) => (
        <li key={line.variant_id ?? `${line.plant_slug}-${index}`} className={`ord-line${line.problem ? ' has-problem' : ''}`}>
          <span className="ord-line__thumb">
            {line.image_url && <img src={imageSrc(line.image_url)} alt="" loading="lazy" decoding="async" />}
          </span>
          <span className="ord-line__info">
            <span className="ord-line__name">{line.plant_name}</span>
            {line.variant_label && <span className="ord-line__size">{line.variant_label}</span>}
            <span className="ord-line__meta">
              {line.quantity} × {line.unit_price_minor == null ? 'Price on request' : money(line.unit_price_minor, currency)}
            </span>
            {line.problem && (
              <span className={`ord-line__problem ord-line__problem--${line.problem.code}`}>{line.problem.message}</span>
            )}
            {extra?.(line, index)}
          </span>
          <span className="ord-line__total">
            {line.line_total_minor == null ? '—' : money(line.line_total_minor, currency)}
          </span>
        </li>
      ))}
    </ul>
  )
}

/**
 * Subtotal, delivery and total. Delivery is confirmed with the order, not charged
 * here; once nothing more is to be added (`freeDelivery`), none is "Free".
 */
export function Totals({ subtotal, delivery = 0, total, currency = 'INR', freeDelivery = false }) {
  return (
    <dl className="ord-totals">
      <div className="ord-totals__row">
        <dt>Subtotal</dt>
        <dd>{money(subtotal, currency)}</dd>
      </div>
      <div className="ord-totals__row">
        <dt>Delivery</dt>
        <dd>{delivery ? money(delivery, currency) : freeDelivery ? 'Free' : 'Confirmed with your order'}</dd>
      </div>
      <div className="ord-totals__row ord-totals__total">
        <dt>Total</dt>
        <dd>{money(total, currency)}</dd>
      </div>
    </dl>
  )
}
