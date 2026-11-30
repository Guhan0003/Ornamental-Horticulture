import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { FOCUSABLE, wrapTarget } from './focus.js'

const CLOSE_MS = 240

const reducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

/**
 * A native modal <dialog>, driven by an `open` flag that lives elsewhere.
 *
 * `showModal()` does the hard parts properly: the page behind becomes inert
 * (Google's button is an iframe, which no hand-made trap can follow focus
 * into), and the dialog sits above everything. This adds what the browser
 * leaves out: Tab wraps from the last control to the first, Esc and a tap
 * on the backdrop ask `onClose` rather than closing behind the store's back,
 * the page behind does not scroll, the sheet slides away before it goes, and
 * focus goes back to what opened it.
 *
 * Returns `rendered` (whether to draw the dialog at all), `closing` (for the
 * slide-away), and the props to spread on the <dialog>.
 */
export function useModalDialog({ open, onClose, returnFocusTo, initialFocus }) {
  const dialogRef = useRef(null)
  const opener = useRef(null)
  const pressedBackdrop = useRef(false)
  const [rendered, setRendered] = useState(open)
  const [closing, setClosing] = useState(false)

  // Drawn as soon as it opens; kept a moment after it closes, to slide away.
  if (open && !rendered) setRendered(true)
  if (open && closing) setClosing(false)
  if (!open && rendered && !closing) setClosing(true)

  useEffect(() => {
    if (!closing) return
    const timer = setTimeout(() => {
      dialogRef.current?.close?.()
      setClosing(false)
      setRendered(false)
    }, reducedMotion() ? 0 : CLOSE_MS)
    return () => clearTimeout(timer)
  }, [closing])

  // Open it as a modal, remembering where focus was, and put focus inside.
  useLayoutEffect(() => {
    const dialog = dialogRef.current
    if (!open || !rendered || !dialog) return
    if (!dialog.open) {
      opener.current = document.activeElement
      dialog.showModal()
    }
    ;(initialFocus?.current ?? dialog).focus({ preventScroll: true })
  }, [open, rendered, initialFocus])

  // Give focus back once it has gone. If what opened it has since been replaced
  // (the Sign in button becomes the account button), `returnFocusTo` stands in.
  const wasRendered = useRef(false)
  useEffect(() => {
    if (rendered) {
      wasRendered.current = true
      return
    }
    if (!wasRendered.current) return
    wasRendered.current = false
    const back = opener.current
    const target = back && back.isConnected && back !== document.body ? back : returnFocusTo?.current
    target?.focus?.({ preventScroll: true })
  }, [rendered, returnFocusTo])

  // The page behind stays where it is. The scrollbar's width is put back as
  // padding, so the page does not shift sideways on a desktop.
  useEffect(() => {
    if (!rendered) return
    const { body, documentElement } = document
    const gap = window.innerWidth - documentElement.clientWidth
    const before = { overflow: body.style.overflow, paddingRight: body.style.paddingRight }
    body.style.overflow = 'hidden'
    if (gap > 0) body.style.paddingRight = `${gap}px`
    return () => {
      body.style.overflow = before.overflow
      body.style.paddingRight = before.paddingRight
    }
  }, [rendered])

  const onKeyDown = (event) => {
    if (event.key !== 'Tab') return
    const dialog = dialogRef.current
    const items = Array.from(dialog.querySelectorAll(FOCUSABLE)).filter(
      (element) => !element.closest('[inert]') && element.getClientRects().length > 0,
    )
    const target = wrapTarget(items, document.activeElement, event.shiftKey)
    if (target) {
      event.preventDefault()
      target.focus()
    }
  }

  const props = {
    ref: dialogRef,
    onKeyDown,
    // Esc: the browser would close it at once; the store decides instead.
    onCancel: (event) => {
      event.preventDefault()
      onClose()
    },
    // A press that starts and ends on the backdrop, so selecting text in a
    // field and letting go outside the sheet does not throw the sheet away.
    onPointerDown: (event) => {
      pressedBackdrop.current = event.target === dialogRef.current
    },
    onClick: (event) => {
      if (pressedBackdrop.current && event.target === dialogRef.current) onClose()
      pressedBackdrop.current = false
    },
  }

  return { rendered, closing, props }
}
