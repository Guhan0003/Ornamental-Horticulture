import { useEffect, useId, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { deleteAccount, downloadMyData, signOutEverywhere } from '../../accountApi.js'
import { saveBlob } from '../../model/download.js'
import { DELETE_WORD, isDeleteConfirmed } from '../../model/profile.js'
import ConfirmDialog from '../parts/ConfirmDialog.jsx'
import { Section } from '../parts/Layout.jsx'
import { useLeave } from '../parts/leaving.js'

/**
 * The customer's rights over their data under India's DPDP Act: a copy of all of
 * it, signing out every device, and deleting the account.
 */
export default function PrivacySection() {
  const { hash } = useLocation()
  // The account menu's "Settings" comes here (/account#settings).
  useEffect(() => {
    if (hash === '#settings') document.getElementById('settings')?.scrollIntoView({ block: 'start' })
  }, [hash])

  return (
    <Section
      id="settings"
      title="Privacy and your data"
      description={
        <>
          What we keep and why is in the <Link to="/privacy/">privacy policy</Link>.
        </>
      }
    >
      <DownloadRow />
      <SignOutEverywhereRow />
      <DeleteRow />
    </Section>
  )
}

function DownloadRow() {
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState({ text: '', error: false })

  async function download() {
    setBusy(true)
    setMessage({ text: '', error: false })
    try {
      const { blob, filename } = await downloadMyData()
      saveBlob(blob, filename)
      setMessage({ text: 'Your data has been downloaded.', error: false })
    } catch (failure) {
      setMessage({ text: failure.message, error: true })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="acct-field-row">
      <div className="acct-value">
        <div>
          <p className="acct-value__text">Download my data</p>
          <p className="acct-hint">Everything we hold about you, as a file you can keep.</p>
        </div>
        <button type="button" className="acct-button acct-button--quiet" onClick={download} disabled={busy}>
          {busy ? 'Preparing…' : 'Download'}
        </button>
      </div>
      <p className={message.error ? 'acct-field-error' : 'acct-done'} aria-live="polite">
        {message.text}
      </p>
    </div>
  )
}

function SignOutEverywhereRow() {
  const leave = useLeave()
  const [asking, setAsking] = useState(false)

  return (
    <div className="acct-field-row">
      <div className="acct-value">
        <div>
          <p className="acct-value__text">Sign out of all devices</p>
          <p className="acct-hint">If you signed in on a phone or computer that isn’t yours.</p>
        </div>
        <button type="button" className="acct-button acct-button--quiet" onClick={() => setAsking(true)}>
          Sign out all
        </button>
      </div>
      {asking && (
        <ConfirmDialog
          title="Sign out of all devices?"
          confirmLabel="Sign out everywhere"
          busyLabel="Signing out…"
          onClose={() => setAsking(false)}
          onConfirm={() =>
            leave(signOutEverywhere, {
              notice: 'You’re signed out on every device.',
              failedNotice: () =>
                'You’re signed out here, but we couldn’t reach the server to sign out your other devices. Sign in and try again.',
            })
          }
        >
          <p>You’ll be signed out here too, and on every phone and computer where you’re signed in.</p>
        </ConfirmDialog>
      )}
    </div>
  )
}

function DeleteRow() {
  const leave = useLeave()
  const inputId = useId()
  const inputRef = useRef(null)
  const [asking, setAsking] = useState(false)
  const [typed, setTyped] = useState('')

  return (
    <div className="acct-field-row">
      <div className="acct-value">
        <div>
          <p className="acct-value__text">Delete my account</p>
          <p className="acct-hint">For good. This can’t be undone.</p>
        </div>
        <button
          type="button"
          className="acct-button acct-button--danger-quiet"
          onClick={() => {
            setTyped('')
            setAsking(true)
          }}
        >
          Delete
        </button>
      </div>
      {asking && (
        <ConfirmDialog
          title="Delete your account?"
          confirmLabel="Delete my account"
          busyLabel="Deleting…"
          danger
          initialFocusRef={inputRef}
          confirmDisabled={!isDeleteConfirmed(typed)}
          onClose={() => setAsking(false)}
          onConfirm={() =>
            leave(deleteAccount, {
              notice: 'Your account has been deleted. Thank you for shopping with us.',
            })
          }
        >
          <p>This can’t be undone. Straight away:</p>
          <ul>
            <li>your name, email, phone and photo are deleted;</li>
            <li>every saved address loses its name, phone, house and street;</li>
            <li>you’re signed out on every device.</li>
          </ul>
          <p>
            Two things are kept: the record of the terms you agreed to, which the law asks us to keep,
            and each address’s city, state and pincode, which on their own say nothing about who you
            are.
          </p>
          <label className="acct-label" htmlFor={inputId}>
            Type {DELETE_WORD} to confirm
          </label>
          <input
            ref={inputRef}
            id={inputId}
            className="acct-input"
            type="text"
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
          />
        </ConfirmDialog>
      )}
    </div>
  )
}
