import { useEffect, useId, useRef, useState } from 'react'

/**
 * "Are you sure?" for the few things on the account pages that can't be taken
 * back: deleting an address or the account, signing out everywhere.
 *
 * Drawn only while it is open. It is the browser's own modal <dialog>, which
 * already keeps focus inside it, makes the page behind it unreachable to a
 * screen reader, and closes on Esc; this adds the rest of what an alert dialog
 * needs. Focus starts on Cancel (or on `initialFocusRef`, like the box the word
 * DELETE is typed into), so a stray Enter never confirms, and goes back to
 * whatever opened it afterwards. A tap on the dimmed page does nothing: the
 * question needs an answer, not a miss.
 *
 * `onConfirm` may return a promise. While it runs both buttons wait; if it
 * fails, its message is shown in the dialog and the customer can try again or
 * cancel. If it succeeds the dialog closes, unless the page has already moved on.
 */
export default function ConfirmDialog({
  title,
  children,
  confirmLabel,
  busyLabel = 'One moment…',
  cancelLabel = 'Cancel',
  danger = false,
  confirmDisabled = false,
  initialFocusRef = null,
  onConfirm,
  onClose,
}) {
  const titleId = useId()
  const bodyId = useId()
  const dialogRef = useRef(null)
  const cancelRef = useRef(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  // Latest values for the native listeners below, which are set up once.
  const busyRef = useRef(busy)
  const onCloseRef = useRef(onClose)
  useEffect(() => {
    busyRef.current = busy
    onCloseRef.current = onClose
  })

  useEffect(() => {
    const dialog = dialogRef.current
    const opener = document.activeElement
    dialog.showModal()
    ;(initialFocusRef?.current ?? cancelRef.current)?.focus()

    // Esc is the browser's "cancel". The page decides whether the dialog is
    // open, so the browser is stopped from closing it on its own, and while the
    // request is running Esc waits like the buttons do.
    const onCancel = (event) => {
      event.preventDefault()
      if (!busyRef.current) onCloseRef.current()
    }
    dialog.addEventListener('cancel', onCancel)
    return () => {
      dialog.removeEventListener('cancel', onCancel)
      if (dialog.open) dialog.close()
      // Back to where the customer was, if it is still on the page.
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus()
    }
    // Run once: the dialog is drawn only while it is open, so mounting is opening.
  }, [])

  async function confirm() {
    setBusy(true)
    setError(null)
    try {
      await onConfirm()
      onClose()
    } catch (failure) {
      setError(failure?.message || 'Something went wrong. Please try again.')
      setBusy(false)
    }
  }

  return (
    <dialog
      ref={dialogRef}
      className="acct-dialog"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby={titleId}
      aria-describedby={bodyId}
    >
      <h2 id={titleId} className="acct-dialog__title">
        {title}
      </h2>
      <div id={bodyId} className="acct-dialog__body">
        {children}
      </div>

      <p className="acct-dialog__error" role="alert">
        {error}
      </p>

      <div className="acct-dialog__actions">
        <button
          ref={cancelRef}
          type="button"
          className="acct-button acct-button--quiet"
          onClick={onClose}
          disabled={busy}
        >
          {cancelLabel}
        </button>
        <button
          type="button"
          className={`acct-button ${danger ? 'acct-button--danger' : 'acct-button--primary'}`}
          onClick={confirm}
          disabled={busy || confirmDisabled}
          aria-busy={busy || undefined}
        >
          {busy ? busyLabel : confirmLabel}
        </button>
      </div>
    </dialog>
  )
}
