import { useEffect, useRef, useState } from 'react'
import { OPEN_CONTACT_EVENT, SECTION_IDS, contactForHash } from '../../model/checklist.js'
import { contactStatus, verifyPrefill } from '../../model/profile.js'
import { WORDS } from '../../model/verify.js'
import { Section } from '../parts/Layout.jsx'
import VerifyFlow from './VerifyFlow.jsx'

/**
 * The customer's email and phone, each with a Verified badge or a way to add it.
 * `onVerified(channel)` runs after a new one is proved, so the page can read the
 * profile again (the verified flags and the checklist live there).
 */
export default function ContactSection({ profile, onVerified }) {
  return (
    <Section
      title="Email and phone"
      description="Each is checked with a code before it counts, so only you can put them on your account."
    >
      <ContactRow channel="email" profile={profile} onVerified={onVerified} />
      <ContactRow channel="phone" profile={profile} onVerified={onVerified} />
    </Section>
  )
}

function ContactRow({ channel, profile, onVerified }) {
  const status = contactStatus(profile, channel)
  const [open, setOpen] = useState(false)
  const [said, setSaid] = useState('')
  const buttonRef = useRef(null)
  const label = channel === 'email' ? 'Email' : 'Phone'

  // Opened from the checklist ("Add and verify your mobile number"), or by
  // arriving at /account#account-phone, when there is something to prove.
  const needsProof = !status.verified
  useEffect(() => {
    if (!needsProof) return undefined
    if (contactForHash(window.location.hash) === channel) setOpen(true)
    const open = (event) => event.detail === channel && setOpen(true)
    window.addEventListener(OPEN_CONTACT_EVENT, open)
    return () => window.removeEventListener(OPEN_CONTACT_EVENT, open)
  }, [channel, needsProof])

  function close() {
    setOpen(false)
    requestAnimationFrame(() => buttonRef.current?.focus())
  }

  return (
    <div id={SECTION_IDS[channel]} className="acct-field-row acct-anchor">
      <div className="acct-value">
        <div>
          <p className="acct-value__label">{label}</p>
          <p className="acct-value__text">
            {status.shown ?? <span className="acct-dim">Not added yet</span>}
            {status.value &&
              (status.verified ? (
                <span className="acct-badge acct-badge--ok">Verified</span>
              ) : (
                <span className="acct-badge">Not verified</span>
              ))}
          </p>
        </div>
        {!open && (
          <button
            ref={buttonRef}
            type="button"
            className="acct-button acct-button--quiet"
            onClick={() => {
              setSaid('')
              setOpen(true)
            }}
            aria-label={`${status.action} ${channel === 'email' ? 'your email' : 'your phone number'}`}
          >
            {status.action}
          </button>
        )}
      </div>

      {open && (
        <VerifyFlow
          channel={channel}
          // "Verify" re-proves the one already there, so it is not refused as a repeat.
          current={status.verified ? status.value : null}
          initial={verifyPrefill(status, channel)}
          onCancel={close}
          onVerified={() => {
            setSaid(`Your ${WORDS[channel].noun} is verified.`)
            close()
            onVerified(channel)
          }}
        />
      )}

      <p className="acct-done" aria-live="polite">
        {said}
      </p>
    </div>
  )
}
