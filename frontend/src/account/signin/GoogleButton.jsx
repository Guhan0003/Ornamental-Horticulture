import { useEffect, useRef, useState } from 'react'
import {
  buttonOptions,
  initializeGoogle,
  isDarkScheme,
  loadGoogleIdentity,
  setCredentialHandler,
} from './googleIdentity.js'

/**
 * "Continue with Google", drawn by Google itself into the box here.
 *
 * The script is fetched the first time a button is shown. While it loads, the
 * box keeps the button's height so nothing jumps when it arrives; if it cannot
 * load (a blocker, a dropped connection), a plain line says so (`failedText`).
 * There is no One Tap prompt: the customer chose to sign in, and chooses how.
 */
export default function GoogleButton({
  clientId,
  onCredential,
  disabled = false,
  failedText = 'Google sign-in isn’t available right now. Use your email or phone below.',
}) {
  const boxRef = useRef(null)
  const [failed, setFailed] = useState(false)

  // The latest handler, so a new function each render does not redraw Google's button.
  const handle = useRef(onCredential)
  handle.current = onCredential

  useEffect(() => setCredentialHandler((credential) => handle.current?.(credential)), [])

  useEffect(() => {
    let cancelled = false
    loadGoogleIdentity().then(
      (id) => {
        const box = boxRef.current
        if (cancelled || !box) return
        initializeGoogle(id, clientId)
        // Matched to the surface it sits on, not just the system setting: the
        // shop is cream even on a phone set to dark.
        const scheme = getComputedStyle(box).colorScheme
        const systemDark = window.matchMedia?.('(prefers-color-scheme: dark)').matches
        box.replaceChildren()
        id.renderButton(box, buttonOptions({ dark: isDarkScheme(scheme, systemDark), width: box.clientWidth }))
      },
      () => !cancelled && setFailed(true),
    )
    return () => {
      cancelled = true
    }
  }, [clientId])

  if (failed) {
    return (
      <p className="signin-google__failed" role="status">
        {failedText}
      </p>
    )
  }

  // `inert` while a request is out, so a second tap cannot start a second sign-in.
  return <div ref={boxRef} className="signin-google" inert={disabled || undefined} />
}
