import '../../styles/signin.css'
import { useCallback, useId, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { closeSignIn, useSession } from '../session.js'
import { safeNext } from './flow.js'
import { signedInNotice } from './names.js'
import { showNotice } from './notice.js'
import SignInFlow from './SignInFlow.jsx'
import { useModalDialog } from './useModalDialog.js'

/**
 * The sign-in sheet any page can ask for with `openSignIn({reason, next})`.
 *
 * A sheet up from the bottom on a phone, where a thumb can reach it, and a card
 * in the middle of a wide screen; the same paper and leaf green as My list.
 * Loaded in its own chunk the first time it is opened.
 *
 * `returnFocusTo` is the account button, for focus to land on once the sheet
 * closes if the Sign in button that opened it has been replaced.
 */
export default function SignInSheet({ returnFocusTo }) {
  const { signIn } = useSession()
  const navigate = useNavigate()
  const titleId = useId()
  const panelRef = useRef(null)

  const { rendered, closing, props } = useModalDialog({
    open: signIn.open,
    onClose: closeSignIn,
    returnFocusTo,
    initialFocus: panelRef,
  })

  // The prompt it was opened with, held while it slides away (the store has
  // cleared it by then), so the reason line does not flicker on the way out.
  const [prompt, setPrompt] = useState(signIn)
  if (signIn.open && signIn !== prompt) setPrompt(signIn)

  const next = safeNext(prompt.next)
  const finish = useCallback(
    (user) => {
      closeSignIn()
      showNotice(signedInNotice(user))
      if (next) navigate(next)
    },
    [navigate, next],
  )

  if (!rendered) return null

  return (
    <dialog
      {...props}
      className={`signin-sheet${closing ? ' is-closing' : ''}`}
      aria-labelledby={titleId}
      aria-modal="true"
    >
      <div ref={panelRef} className="signin-sheet__panel" tabIndex={-1}>
        <button type="button" className="signin-sheet__close" aria-label="Close sign-in" onClick={closeSignIn}>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M6 6l12 12M18 6 6 18" />
          </svg>
        </button>
        {/* The flow goes with the sheet, so each opening starts afresh. */}
        <SignInFlow titleId={titleId} headingLevel={2} reason={prompt.reason} onSignedIn={finish} />
      </div>
    </dialog>
  )
}
