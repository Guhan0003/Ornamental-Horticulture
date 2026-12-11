import { useState } from 'react'
import { formatRupees } from './board.js'

/**
 * Writing down a refund the shop has already made.
 *
 * Deliberately not a confirm dialog: a refund needs an amount and the provider's
 * reference typed in, and both have to be right, so it is a small form with the
 * numbers in front of you. Nothing here moves money — PayU's dashboard does that
 * — and the wording says so, because a button that looks like it refunds would
 * be pressed expecting it to.
 *
 * The amount is shown and typed in rupees, and sent in paise, like every other
 * price in the shop. It starts at what is still out, which is the usual case.
 */
export default function RefundForm({ order, onRefund }) {
  const left = Math.max(order.paid_minor - order.refunded_minor, 0)
  const [open, setOpen] = useState(false)
  const [rupees, setRupees] = useState(() => (left / 100).toFixed(2))
  const [reference, setReference] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  if (!open) {
    return (
      <button type="button" className="btn btn--ghost" onClick={() => setOpen(true)}>
        Record a refund
      </button>
    )
  }

  // Rupees in, paise out. Rounded, never floored: 499.99 is 49999 paise.
  const amountMinor = Math.round(Number(rupees) * 100)
  const tooMuch = amountMinor > left
  const ready = amountMinor > 0 && !tooMuch && reference.trim() !== '' && !busy

  async function submit(event) {
    event.preventDefault()
    if (!ready) return
    setBusy(true)
    setError('')
    try {
      await onRefund(order, { amountMinor, reference: reference.trim(), note: note.trim() })
      setOpen(false)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="ord-refund" onSubmit={submit}>
      <p className="admin__hint">
        Refund in PayU first, then record it here. This only writes it down; it does not
        move any money. {formatRupees(left)} of {formatRupees(order.paid_minor)} is still out.
      </p>

      <label className="field">
        <span>Amount refunded (₹)</span>
        <input
          type="number"
          step="0.01"
          min="0.01"
          max={(left / 100).toFixed(2)}
          value={rupees}
          onChange={(event) => setRupees(event.target.value)}
          disabled={busy}
          autoFocus
        />
      </label>
      {tooMuch && (
        <em className="field__error">That is more than the {formatRupees(left)} still out.</em>
      )}

      <label className="field">
        <span>PayU refund id or bank UTR</span>
        <input
          type="text"
          value={reference}
          onChange={(event) => setReference(event.target.value)}
          placeholder="e.g. 1234567890"
          maxLength={120}
          disabled={busy}
          required
        />
      </label>

      <label className="field">
        <span>Note (optional)</span>
        <input
          type="text"
          value={note}
          onChange={(event) => setNote(event.target.value)}
          placeholder="Why it was refunded"
          maxLength={500}
          disabled={busy}
        />
      </label>

      {error && <p className="form__error">{error}</p>}

      <div className="ord-refund__actions">
        <button type="submit" className="btn" disabled={!ready}>
          {busy ? 'Saving…' : 'Save refund'}
        </button>
        <button
          type="button"
          className="btn btn--ghost"
          onClick={() => setOpen(false)}
          disabled={busy}
        >
          Not now
        </button>
      </div>
    </form>
  )
}
