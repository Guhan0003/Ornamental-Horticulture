import { useEffect, useRef, useState } from 'react'

/**
 * Asks before one of the shop's buttons does anything. `text` is from
 * board.confirmText. With `needsReason`, a reason must be written first
 * (cancelling). While `busy`, both buttons are off, so a double tap sends once.
 */
export default function ConfirmDialog({ text, needsReason = false, busy = false, error = '', onYes, onNo }) {
  const [reason, setReason] = useState('')
  const first = useRef(null)

  useEffect(() => {
    first.current?.focus()
    const onKey = (event) => {
      if (event.key === 'Escape' && !busy) onNo()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [busy, onNo])

  const ready = !needsReason || reason.trim().length > 0

  return (
    <div className="ord-modal" role="presentation" onClick={() => !busy && onNo()}>
      <div
        className="ord-modal__box"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="ord-confirm-title"
        aria-describedby="ord-confirm-detail"
        onClick={(event) => event.stopPropagation()}
      >
        <h2 id="ord-confirm-title">{text.title}</h2>
        <p id="ord-confirm-detail" className="ord-modal__detail">
          {text.detail}
        </p>
        {text.lines?.length > 0 && (
          <ul className="ord-modal__lines">
            {text.lines.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        )}
        {needsReason && (
          <label className="ord-modal__reason">
            <span>Reason (the customer sees it)</span>
            <textarea
              ref={first}
              rows={3}
              maxLength={500}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              disabled={busy}
            />
          </label>
        )}
        {error && (
          <p className="form__error" role="alert">
            {error}
          </p>
        )}
        <div className="ord-modal__buttons">
          <button type="button" className="btn btn--ghost" onClick={onNo} disabled={busy} ref={needsReason ? undefined : first}>
            {text.no}
          </button>
          <button
            type="button"
            className={`btn ${needsReason ? 'btn--danger' : 'btn--primary'}`}
            onClick={() => onYes(reason.trim())}
            disabled={busy || !ready}
          >
            {busy ? 'Working…' : text.yes}
          </button>
        </div>
      </div>
    </div>
  )
}
