import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { getPayment } from '../account/accountApi.js'
import { openSignIn, useSession } from '../account/session.js'
import { formatPrice } from '../lib/commerce.js'

const COPY = {
  captured: {
    title: 'Paid',
    lede: 'The shop has this payment. Your receipt is below.',
  },
  failed: {
    title: 'Payment didn’t go through',
    lede: 'Nothing was recorded as paid. You can go back to your cart and try again, or send it on WhatsApp.',
  },
  created: {
    title: 'Not confirmed yet',
    lede: 'We don’t have a confirmed payment for this receipt. If money left your account, the shop can see it from the receipt below.',
  },
}

/**
 * Where a payment lands. The receipt is in the address; the amount and the
 * outcome are read from the server. A flag in the query string is ignored,
 * because anyone can put one there.
 */
export default function PaymentResult() {
  const { receipt = '' } = useParams()
  const { status } = useSession()
  const [payment, setPayment] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (status !== 'signed_in') return
    let cancelled = false
    getPayment(receipt)
      .then((row) => {
        if (!cancelled) setPayment(row)
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || 'That payment could not be found.')
      })
    return () => {
      cancelled = true
    }
  }, [status, receipt])

  const copy = COPY[payment?.status] ?? COPY.created

  return (
    <main className="page">
      <section className="card">
        <p className="brand">StomatalWorld</p>
        {status === 'unknown' || (status === 'signed_in' && !payment && !error) ? (
          <h1 className="title">Checking…</h1>
        ) : status !== 'signed_in' ? (
          <>
            <h1 className="title">Your payment</h1>
            <p className="lede">Sign in to see whether this payment went through.</p>
            <p className="status">{receipt}</p>
            <p>
              <button
                type="button"
                className="status"
                onClick={() => openSignIn({ reason: 'Sign in to see your payment', next: `/payment/${receipt}` })}
              >
                Sign in
              </button>
            </p>
          </>
        ) : error ? (
          <>
            <h1 className="title">Not found</h1>
            <p className="lede">{error}</p>
          </>
        ) : (
          <>
            <h1 className="title">{copy.title}</h1>
            <p className="lede">{copy.lede}</p>
            <p className="status">
              {formatPrice(payment.amount_minor, payment.currency)} · {payment.receipt}
            </p>
          </>
        )}
        <p>
          <Link className="status" to="/">
            Back to the shop
          </Link>
        </p>
      </section>
    </main>
  )
}
