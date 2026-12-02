import { useEffect, useState } from 'react'
import * as api from '../../lib/api.js'
import { formatPrice } from '../../lib/commerce.js'

const when = (iso) =>
  new Date(iso).toLocaleString(undefined, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })

const STATUS = { created: 'Started', captured: 'Paid', failed: 'Failed' }

/**
 * Payments the shop has taken. Read only: nothing here captures or refunds.
 */
export default function Payments() {
  const [rows, setRows] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    api.listPayments().then(setRows).catch((err) => setError(err.message))
  }, [])

  if (error) return <p className="form__error" role="alert">{error}</p>
  if (!rows) return <div className="admin-loading">Loading payments…</div>

  return (
    <>
      <div className="admin__head">
        <div>
          <h1>Payments</h1>
          <p className="admin__sub">
            {rows.length} {rows.length === 1 ? 'payment' : 'payments'}, newest first
          </p>
        </div>
      </div>
      {rows.length === 0 ? (
        <div className="admin-empty">
          <h2>No payments yet</h2>
          <p>They show up here once a customer pays from the cart.</p>
        </div>
      ) : (
        <ul className="pay-list">
          {rows.map((row) => (
            <li key={row.receipt} className="pay-list__row">
              <span className="pay-list__receipt">{row.receipt}</span>
              <span>{formatPrice(row.amount_minor, row.currency)}</span>
              <span>{STATUS[row.status] ?? row.status}</span>
              <span>{row.provider}</span>
              <time dateTime={row.created_at}>{when(row.created_at)}</time>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
