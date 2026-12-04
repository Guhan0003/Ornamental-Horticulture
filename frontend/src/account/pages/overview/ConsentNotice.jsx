import { useState } from 'react'
import { Link } from 'react-router-dom'
import { acceptConsents } from '../../accountApi.js'

/**
 * Shown when the terms or the privacy policy have changed since the customer
 * last agreed. India's DPDP Act wants a record of what was agreed and when, so
 * the agreement is a button press the server records, never assumed.
 * `onAccepted` gets the server's answer.
 */
export default function ConsentNotice({ onAccepted }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  async function accept() {
    setBusy(true)
    setError(null)
    try {
      onAccepted(await acceptConsents())
    } catch (failure) {
      setError(failure.message)
      setBusy(false)
    }
  }

  return (
    <section className="acct-consent" aria-labelledby="acct-consent-title">
      <h2 id="acct-consent-title" className="acct-section__title">
        We’ve updated our terms
      </h2>
      <p className="acct-section__description">
        Please read the <Link to="/terms/">terms</Link> and the <Link to="/privacy/">privacy policy</Link>{' '}
        and agree to them before your next order.
      </p>
      <div className="acct-actions">
        <button type="button" className="acct-button acct-button--primary" onClick={accept} disabled={busy}>
          {busy ? 'Saving…' : 'I agree'}
        </button>
      </div>
      <p className="acct-field-error" aria-live="polite">
        {error}
      </p>
    </section>
  )
}
