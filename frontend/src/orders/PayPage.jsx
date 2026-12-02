import { useCallback, useEffect, useState } from 'react'
import { Link, Navigate, useNavigate, useParams } from 'react-router-dom'
import {
  cancelOrder,
  confirmRazorpayPayment,
  getOrder,
  simulatePayment,
  startPayment,
} from '../account/accountApi.js'
import { AccountPage, LoadError, Section, Skeleton } from '../account/pages/parts/Layout.jsx'
import { usePageTitle } from '../account/pages/parts/hooks.js'
import { formatCountdown, money, secondsUntil } from './model.js'
import { submitPayu } from './payu.js'

const HOSTED_BY = { payu: 'PayU', razorpay: 'Razorpay' }

/**
 * /orders/:id/pay — paying for an order that is waiting for its payment.
 *
 * With PayU (what the shop uses), one "Pay" button: it opens a fresh attempt on
 * the server and posts its signed form to PayU's page, where the customer pays
 * by UPI, card or netbanking. PayU sends them back to the order's page, which
 * says whether it went through. Razorpay, built and unused, opens its window here.
 *
 * With the simulated provider (development), the TEST page: it says plainly that
 * no money moves and offers "Pay (test)" and "Fail (test)".
 *
 * Either way it shows the amount and how long the order waits, and after a
 * failure the customer can try again or cancel.
 */
export default function PayPage() {
  const { id } = useParams()
  usePageTitle('Payment')
  const navigate = useNavigate()

  const [order, setOrder] = useState(null)
  const [payment, setPayment] = useState(null)
  const [state, setState] = useState({ status: 'loading', error: null })
  const [busy, setBusy] = useState(null)
  const [failed, setFailed] = useState(false)
  const [message, setMessage] = useState(null)
  const [left, setLeft] = useState(null)

  // The test page opens its attempt straight away; a real provider's attempt is
  // opened only when "Pay" is pressed, because PayU takes each txnid once.
  const open = useCallback(async () => {
    const fresh = await getOrder(id)
    setOrder(fresh)
    if (!fresh.can_pay || fresh.payment_provider !== 'simulated') return { order: fresh }
    setPayment(await startPayment(id))
    return { order: fresh }
  }, [id])

  useEffect(() => {
    let gone = false
    open()
      .then(({ order: fresh }) => {
        if (gone) return
        setFailed(fresh.payment_status === 'failed')
        setState({ status: 'ready', error: null })
      })
      .catch((error) => !gone && setState({ status: 'error', error }))
    return () => {
      gone = true
    }
  }, [open])

  // Back from PayU's page with the browser's Back button: this page comes out
  // of the back-forward cache as it was left, "Opening PayU…" and all.
  useEffect(() => {
    const shown = (event) => {
      if (!event.persisted) return
      setBusy(null)
      getOrder(id)
        .then((fresh) => {
          setOrder(fresh)
          setFailed(fresh.payment_status === 'failed')
        })
        .catch(() => {})
    }
    window.addEventListener('pageshow', shown)
    return () => window.removeEventListener('pageshow', shown)
  }, [id])

  // How long the order still waits for its payment, ticking once a second.
  useEffect(() => {
    if (!order?.pay_by) return
    const tick = () => setLeft(secondsUntil(order.pay_by))
    tick()
    const timer = setInterval(tick, 1000)
    return () => clearInterval(timer)
  }, [order?.pay_by])

  const back = { to: `/orders/${id}`, label: 'Your order' }

  if (state.status !== 'ready') {
    return (
      <AccountPage title="Payment" back={back}>
        {state.status === 'loading' ? (
          <Skeleton lines={4} label="Opening the payment…" />
        ) : (
          <LoadError error={state.error} onRetry={() => window.location.reload()} what="the payment" />
        )}
      </AccountPage>
    )
  }

  // Paid already (a second tab, the back button): the order page says so.
  if (order.payment_status === 'paid') return <Navigate to={`/orders/${id}`} replace />

  const amount = money(payment?.amount_minor ?? order.total_minor, payment?.currency ?? order.currency)
  const hostedBy = HOSTED_BY[order.payment_provider]

  function gone(error) {
    if (error.code === 'nothing_to_pay') {
      navigate(`/orders/${id}`, { replace: true })
      return true
    }
    return false
  }

  async function payHosted() {
    setBusy('hosted')
    setMessage(null)
    try {
      const attempt = await startPayment(id)
      if (attempt.mode === 'payu') {
        // Leaves the shop for PayU's page; "Opening PayU…" stays until it does.
        submitPayu(attempt.action, attempt.fields)
        return
      }
      if (attempt.mode === 'razorpay') {
        const { openRazorpay } = await import('./razorpay.js')
        await openRazorpay(attempt, {
          onPaid: async (paid) => {
            const after = await confirmRazorpayPayment(id, {
              razorpay_order_id: paid.razorpay_order_id,
              razorpay_payment_id: paid.razorpay_payment_id,
              razorpay_signature: paid.razorpay_signature,
            })
            navigate(`/orders/${id}`, { replace: true, state: { notice: `Payment received · ${after.number}` } })
          },
        })
      }
    } catch (error) {
      if (gone(error)) return
      setMessage(error.message)
    }
    setBusy(null)
  }

  async function payTest(outcome) {
    setBusy(outcome)
    setMessage(null)
    try {
      const after = await simulatePayment(id, payment.payment_id, outcome)
      if (outcome === 'success') {
        navigate(`/orders/${id}`, { replace: true, state: { notice: `Payment received · ${after.number}` } })
        return
      }
      setOrder(after)
      setFailed(true)
      setMessage('The test payment failed. Nothing was charged. Try again, or cancel the order.')
    } catch (error) {
      if (error.code === 'payment_closed') {
        // That attempt had ended (failed, perhaps in another tab): open a new one.
        await retry('That payment had already ended, so a new one is ready. Tap Pay again.')
      } else if (gone(error)) {
        return
      } else {
        setMessage(error.message)
      }
    }
    setBusy(null)
  }

  async function retry(note = null) {
    setBusy('retry')
    setMessage(null)
    try {
      const attempt = await startPayment(id)
      setPayment(attempt)
      setFailed(false)
      setOrder(await getOrder(id))
      if (note) setMessage(note)
    } catch (error) {
      if (gone(error)) return
      setMessage(error.message)
    }
    setBusy(null)
  }

  async function cancel() {
    setBusy('cancel')
    setMessage(null)
    try {
      const after = await cancelOrder(id, 'Cancelled at payment.')
      navigate(`/orders/${id}`, { replace: true, state: { notice: `Order ${after.number} cancelled` } })
    } catch (error) {
      setMessage(error.message)
      setBusy(null)
    }
  }

  if (!order.can_pay) {
    return (
      <AccountPage title="Payment" back={back}>
        <div className="acct-empty">
          <p className="acct-empty__title">There’s nothing to pay on this order</p>
          <p className="acct-hint">
            {order.status === 'cancelled' ? 'It was cancelled.' : 'Its payment is taken when the shop confirms it.'}
          </p>
          <Link className="acct-button acct-button--primary" to={`/orders/${id}`}>
            See the order
          </Link>
        </div>
      </AccountPage>
    )
  }

  const expired = left === 0
  const cancelButton = (
    <button type="button" className="acct-button acct-button--danger-quiet" disabled={Boolean(busy)} onClick={cancel}>
      {busy === 'cancel' ? 'Cancelling…' : 'Cancel order'}
    </button>
  )

  const amountSection = (
    <Section title="Amount">
      <p className="ord-amount">{amount}</p>
      {left !== null && (
        <p className="acct-hint" aria-live="off">
          {expired
            ? 'The time to pay has run out, so this order will be cancelled.'
            : `Pay within ${formatCountdown(left)}, or the order is cancelled and its plants go back on sale.`}
        </p>
      )}
    </Section>
  )

  const alert = (
    <p className="ord-alert" role="status" aria-live="polite" hidden={!message}>
      {message}
    </p>
  )

  if (hostedBy) {
    return (
      <AccountPage title={`Pay for ${order.number}`} back={back}>
        {amountSection}
        {failed && !message && (
          <p className="ord-alert" role="status">
            Your last payment didn’t go through. Nothing was charged. You can try again.
          </p>
        )}
        {alert}
        <div className="acct-actions ord-pay-actions">
          <button
            type="button"
            className="acct-button acct-button--primary"
            disabled={Boolean(busy) || expired}
            onClick={payHosted}
          >
            {busy === 'hosted' ? `Opening ${hostedBy}…` : failed ? `Try again · ${amount}` : `Pay ${amount}`}
          </button>
          {cancelButton}
        </div>
        <p className="acct-hint ord-pay-hint">
          You pay on {hostedBy}’s secure page, by UPI, card or netbanking. Your payment details never come to us.
        </p>
      </AccountPage>
    )
  }

  return (
    <AccountPage title={`Pay for ${order.number}`} back={back}>
      <div className="ord-test-banner" role="note">
        <strong>TEST PAYMENT — no real money moves.</strong> This shop isn’t taking real payments yet; these buttons
        only pretend.
      </div>

      {amountSection}
      {alert}

      <div className="acct-actions ord-pay-actions">
        {failed ? (
          <>
            <button type="button" className="acct-button acct-button--primary" disabled={Boolean(busy) || expired} onClick={() => retry()}>
              {busy === 'retry' ? 'One moment…' : 'Try again'}
            </button>
            {cancelButton}
          </>
        ) : (
          <>
            <button
              type="button"
              className="acct-button acct-button--primary"
              disabled={Boolean(busy) || !payment || expired}
              onClick={() => payTest('success')}
            >
              {busy === 'success' ? 'Paying…' : `Pay ${amount} (test)`}
            </button>
            <button
              type="button"
              className="acct-button acct-button--quiet"
              disabled={Boolean(busy) || !payment || expired}
              onClick={() => payTest('failure')}
            >
              {busy === 'failure' ? 'One moment…' : 'Fail (test)'}
            </button>
          </>
        )}
      </div>
    </AccountPage>
  )
}
