import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import * as api from '../../lib/api.js'
import { useAuth } from '../AuthContext.jsx'
import { addressLines, dayLabel, formatPhone, indiaDay } from './board.js'

/**
 * The packing slip that goes in the box: a plain white page, opened in its own
 * tab from an order, that asks to print as soon as it is ready.
 *
 * Who it goes to, where, and each plant with a square to tick while packing.
 * No prices, no totals, no payment, no email: the box may be a gift.
 */
export default function PackingSlip() {
  const { publicId } = useParams()
  const { signOut } = useAuth()
  const [order, setOrder] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    document.body.classList.add('is-slip')
    return () => document.body.classList.remove('is-slip')
  }, [])

  useEffect(() => {
    let gone = false
    api
      .getOrder(publicId)
      .then((found) => {
        if (gone) return
        setOrder(found)
        document.title = `Packing slip ${found.number}`
        // Once the page has painted, so the print preview isn't blank.
        setTimeout(() => {
          try {
            window.print()
          } catch {
            /* the Print button is still there */
          }
        }, 400)
      })
      .catch((err) => {
        if (gone) return
        if (err.status === 401) signOut()
        else setError(err.message)
      })
    return () => {
      gone = true
    }
  }, [publicId, signOut])

  if (error) return <p className="slip slip--message">{error}</p>
  if (!order) return <p className="slip slip--message">Getting the slip ready…</p>

  return (
    <main className="slip">
      <header className="slip__head">
        <span className="slip__brand">StomatalWorld</span>
        <span className="slip__number">{order.number}</span>
        <span className="slip__date">{dayLabel(indiaDay(order.placed_at))} {indiaDay(order.placed_at).slice(0, 4)}</span>
      </header>

      <section className="slip__to">
        <h2>To</h2>
        <address>
          <strong>{order.recipient_name}</strong>
          {addressLines(order).map((line, index) => (
            <span key={index}>{line}</span>
          ))}
          <span>{formatPhone(order.recipient_phone)}</span>
        </address>
      </section>

      {order.customer_note && (
        <section className="slip__note">
          <h2>Note</h2>
          <p>{order.customer_note}</p>
        </section>
      )}

      <section>
        <h2>In this box</h2>
        <ul className="slip__items">
          {order.items.map((item, index) => (
            <li key={index}>
              <span className="slip__tick" aria-hidden="true" />
              <span className="slip__name">
                {item.plant_name}
                {item.variant_label && <span className="slip__size"> · {item.variant_label}</span>}
              </span>
              <span className="slip__qty">×{item.quantity}</span>
            </li>
          ))}
        </ul>
      </section>

      <footer className="slip__foot">Thank you for growing with StomatalWorld.</footer>

      <div className="slip__actions">
        <button type="button" onClick={() => window.print()}>
          Print
        </button>
        <button type="button" onClick={() => window.close()}>
          Close
        </button>
      </div>
    </main>
  )
}
