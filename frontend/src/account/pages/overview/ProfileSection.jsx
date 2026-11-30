import { useId, useRef, useState } from 'react'
import { updateProfile } from '../../accountApi.js'
import { NAME_MAX, validateName } from '../../model/profile.js'
import { SECTION_IDS } from '../../model/checklist.js'
import { Section } from '../parts/Layout.jsx'

/**
 * The customer's name, edited where it is shown, and whether they want to hear
 * from the shop. `onSaved` gets the whole profile the server answers with, so the
 * page (and its checklist) stays in step without asking again.
 */
export default function ProfileSection({ profile, onSaved }) {
  return (
    <Section id={SECTION_IDS.name} title="Your details">
      <NameField profile={profile} onSaved={onSaved} />
      <MarketingToggle profile={profile} onSaved={onSaved} />
    </Section>
  )
}

function NameField({ profile, onSaved }) {
  const inputId = useId()
  const errorId = useId()
  const inputRef = useRef(null)
  const editRef = useRef(null)
  const name = profile.name?.trim() ?? ''
  // No name yet: the box is open from the start, because the checklist sends
  // the customer here to type one.
  const [editing, setEditing] = useState(!name)
  const [draft, setDraft] = useState(name)
  const [error, setError] = useState(null)
  const [saving, setSaving] = useState(false)
  const [said, setSaid] = useState('')

  function startEditing() {
    setDraft(name)
    setError(null)
    setSaid('')
    setEditing(true)
    // After the box is drawn.
    requestAnimationFrame(() => inputRef.current?.focus())
  }

  function stopEditing() {
    setEditing(false)
    setError(null)
    requestAnimationFrame(() => editRef.current?.focus())
  }

  async function save(event) {
    event.preventDefault()
    const { value, error: problem } = validateName(draft)
    if (problem) {
      setError(problem)
      inputRef.current?.focus()
      return
    }
    if (value === name) {
      stopEditing()
      return
    }
    setSaving(true)
    setError(null)
    try {
      onSaved(await updateProfile({ name: value }))
      setSaid('Your name is saved.')
      stopEditing()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="acct-field-row">
      {editing ? (
        <form className="acct-inline-form" onSubmit={save} noValidate>
          <label className="acct-label" htmlFor={inputId}>
            Your name
          </label>
          <div className="acct-inline-form__row">
            <input
              ref={inputRef}
              id={inputId}
              className="acct-input"
              type="text"
              autoComplete="name"
              maxLength={NAME_MAX + 20}
              value={draft}
              disabled={saving}
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? errorId : undefined}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Escape' && name) {
                  event.preventDefault()
                  stopEditing()
                }
              }}
            />
            <button type="submit" className="acct-button acct-button--primary" disabled={saving}>
              {saving ? 'Saving…' : 'Save'}
            </button>
            {name && (
              <button
                type="button"
                className="acct-button acct-button--quiet"
                onClick={stopEditing}
                disabled={saving}
              >
                Cancel
              </button>
            )}
          </div>
          <p id={errorId} className="acct-field-error" aria-live="polite">
            {error}
          </p>
        </form>
      ) : (
        <div className="acct-value">
          <div>
            <p className="acct-value__label">Name</p>
            <p className="acct-value__text">{name}</p>
          </div>
          <button
            ref={editRef}
            type="button"
            className="acct-button acct-button--quiet"
            onClick={startEditing}
            aria-label="Change your name"
          >
            Change
          </button>
        </div>
      )}
      <p className="visually-hidden" aria-live="polite">
        {said}
      </p>
    </div>
  )
}

function MarketingToggle({ profile, onSaved }) {
  const id = useId()
  const hintId = useId()
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState(null)

  async function toggle(event) {
    const wanted = event.target.checked
    setSaving(true)
    setError(null)
    try {
      onSaved(await updateProfile({ marketing_opt_in: wanted }))
    } catch (failure) {
      // The box follows the saved choice, so on a failure it simply stays put.
      setError(failure.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="acct-field-row">
      <div className="acct-switch-row">
        <div>
          <label className="acct-label" htmlFor={id}>
            News and offers
          </label>
          <p id={hintId} className="acct-hint">
            Now and then: new plants, seasonal care, the odd offer. Orders and deliveries are always
            sent, whatever you choose here.
          </p>
        </div>
        <input
          id={id}
          className="acct-switch"
          type="checkbox"
          role="switch"
          checked={profile.marketing_opt_in}
          disabled={saving}
          aria-describedby={hintId}
          onChange={toggle}
        />
      </div>
      <p className="acct-field-error" aria-live="polite">
        {error}
      </p>
    </div>
  )
}
