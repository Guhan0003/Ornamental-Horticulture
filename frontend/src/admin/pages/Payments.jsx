import { useCallback, useEffect, useState } from 'react'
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

const STATUS = { created: 'Started', succeeded: 'Paid', failed: 'Failed' }
const PROVIDER = { payu: 'PayU', razorpay: 'Razorpay', simulated: 'Test', manual: 'By hand' }
const ACTION = { email_order_received: '“Order received” email' }

/**
 * Every attempt to pay for an order, newest first: which order, how much, how it
 * ended, the method, PayU's payment id (mihpayid) and the bank's reference, to
 * look it up in PayU's dashboard. A payment that arrived after the order was
 * cancelled, or a second one, is flagged "Refund due"; refunds are made in
 * PayU's dashboard for now.
 *
 * Above the list, any follow-up a payment set off that kept failing (today, the
 * "Order received" email), with a button to try it again.
 */
export default function Payments() {
  const [rows, setRows] = useState(null)
  const [stuck, setStuck] = useState([])
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(null)

  const load = useCallback(
    () =>
      Promise.all([api.listPayments(), api.listFailedPaymentTasks()])
        .then(([payments, failed]) => {
          setRows(payments)
          setStuck(failed)
        })
        .catch((err) => setError(err.message)),
    [],
  )

  useEffect(() => {
    load()
  }, [load])

  async function retry(id) {
    setBusy(id)
    try {
      await api.retryPaymentTask(id)
      await load()
    } catch (err) {
      setError(err.message)
    }
    setBusy(null)
  }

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
      {stuck.length > 0 && (
        <section className="pay-stuck" aria-labelledby="pay-stuck-title">
          <h2 id="pay-stuck-title">Didn’t go through after payment</h2>
          <ul>
            {stuck.map((task) => (
              <li key={task.id}>
                <span>
                  {task.order_number} · {ACTION[task.action] ?? task.action}
                </span>
                <span className="pay-stuck__error">{task.last_error}</span>
                <button type="button" disabled={busy === task.id} onClick={() => retry(task.id)}>
                  {busy === task.id ? 'Trying…' : 'Try again'}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {rows.length === 0 ? (
        <div className="admin-empty">
          <h2>No payments yet</h2>
          <p>They show up here once a customer pays for an order.</p>
        </div>
      ) : (
        <ul className="pay-list">
          {rows.map((row, index) => (
            <li key={row.receipt ?? `${row.order_number}-${index}`} className="pay-list__row">
              <span className="pay-list__receipt">{row.order_number}</span>
              <span>{formatPrice(row.amount_minor, row.currency)}</span>
              <span title={row.failure_reason || undefined}>
                {STATUS[row.status] ?? row.status}
                {row.refund_due ? ' · Refund due' : ''}
              </span>
              <span>
                {PROVIDER[row.provider] ?? row.provider}
                {row.method ? ` · ${row.method}` : ''}
              </span>
              <span className="pay-list__receipt">
                {row.provider_payment_id || row.receipt || ''}
                {row.bank_ref ? ` · Bank ref ${row.bank_ref}` : ''}
              </span>
              <time dateTime={row.paid_at || row.created_at}>{when(row.paid_at || row.created_at)}</time>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
