import { useState } from 'react'
import { openSignIn } from '../account/session.js'
import { pay } from './pay.js'

/**
 * The cart's pay action, loaded only when a provider is actually switched on.
 * A guest is asked to sign in. A signed-in customer posts PayU's form, or
 * opens Razorpay, depending on which one the server named.
 */
export default function PayActions({ mode, provider, total, canPay }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function start() {
    if (mode !== 'account') {
      openSignIn({ reason: 'Sign in to pay for your plants' })
      return
    }
    setBusy(true)
    setError('')
    try {
      await pay(provider)
      // PayU navigates away. Razorpay's window is open; they may close it.
      if (provider !== 'payu') setBusy(false)
    } catch (err) {
      setError(err.message || 'The payment could not be started.')
      setBusy(false)
    }
  }

  const label = mode === 'account' ? (total ? `Pay ${total}` : 'Pay') : 'Sign in to pay'
  const hosted = provider === 'razorpay' ? 'Razorpay’s window' : 'PayU’s page'

  return (
    <>
      <button type="button" className="my-list__send" onClick={start} disabled={busy || (mode === 'account' && !canPay)}>
        {busy ? 'Opening payment…' : label}
      </button>
      {error && (
        <p className="my-list__problem" role="alert">
          {error}
        </p>
      )}
      <p className="my-list__hint">You pay on {hosted}. Card and UPI details never come to us.</p>
    </>
  )
}
