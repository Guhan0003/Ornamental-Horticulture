import { useEffect, useId, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { lookupPincode } from '../../accountApi.js'
import PhoneField from '../../ui/PhoneField.jsx'
import {
  LABELS,
  LIMITS,
  firstInvalidField,
  isPincode,
  pincodeDigits,
  pincodeHint,
  suggestedState,
  validateAddress,
} from '../../model/address.js'
import { STATES, UNION_TERRITORIES } from '../../model/states.js'

/**
 * The form for adding or changing an address.
 *
 * It checks what it can as the customer goes (the same rules as the server, from
 * model/address.js) but only starts pointing at problems once they have tried to
 * save, so nobody is told off for a field they haven't reached. The pincode is
 * looked up as soon as it is whole: it fills in an empty state and says how long
 * delivery takes. It never refuses a state that doesn't match, because postal
 * circles don't follow state borders exactly.
 *
 * `onSubmit(draft)` saves; if it throws, its message is shown at the top and
 * everything typed stays. Cancel is a link to `cancelTo`, or, inside another
 * page (checkout adds an address in place), a button that calls `onCancel`.
 */
export default function AddressForm({ initial, submitLabel, savingLabel = 'Saving…', cancelTo, onCancel = null, onSubmit }) {
  const base = useId()
  const id = (field) => `${base}-${field}`
  const errorBoxRef = useRef(null)

  const [draft, setDraft] = useState(initial)
  const [tried, setTried] = useState(false)
  const [saving, setSaving] = useState(false)
  const [serverError, setServerError] = useState(null)
  const [lookup, setLookup] = useState(null)
  const [filled, setFilled] = useState(null)
  const latestPin = useRef(null)
  // The state as it is now, for a lookup that answers after the customer may
  // have chosen one: what they chose is never replaced.
  const stateRef = useRef(initial.state)
  useEffect(() => {
    stateRef.current = draft.state
  }, [draft.state])

  const errors = tried ? validateAddress(draft) : {}

  const set = (field, value) => setDraft((current) => ({ ...current, [field]: value }))

  async function look(pin) {
    latestPin.current = pin
    try {
      const result = await lookupPincode(pin)
      // An answer for a pincode that has since been changed is no longer news.
      if (latestPin.current !== pin) return
      setLookup(result)
      const chosen = stateRef.current
      const state = suggestedState(chosen, result)
      if (state !== chosen) {
        set('state', state)
        setFilled(state)
      }
    } catch {
      // Only a hint: without it the form works just the same.
      if (latestPin.current === pin) setLookup(null)
    }
  }

  // An address being edited already has a pincode: say its delivery window.
  useEffect(() => {
    if (isPincode(initial.pincode)) look(initial.pincode)
    // Once, for the address the form opened with.
  }, [])

  function changePincode(text) {
    const pin = pincodeDigits(text)
    set('pincode', pin)
    setFilled(null)
    if (isPincode(pin)) {
      if (pin !== latestPin.current) look(pin)
    } else {
      latestPin.current = null
      setLookup(null)
    }
  }

  async function submit(event) {
    event.preventDefault()
    setTried(true)
    const problems = validateAddress(draft)
    const first = firstInvalidField(problems)
    if (first) {
      focusField(first)
      return
    }
    setSaving(true)
    setServerError(null)
    try {
      await onSubmit(draft)
    } catch (failure) {
      setServerError(failure.message || 'We couldn’t save the address. Please try again.')
      setSaving(false)
      requestAnimationFrame(() => errorBoxRef.current?.focus())
    }
  }

  function focusField(field) {
    const target =
      field === 'label'
        ? document.querySelector(`input[name="${base}-label"]:checked`) ??
          document.querySelector(`input[name="${base}-label"]`)
        : document.getElementById(id(field))
    target?.focus()
  }

  const hint = pincodeHint({ state: draft.state, lookup, filled })
  const errorCount = Object.keys(errors).length

  /** What every text field shares: its id, value, and the words that describe it. */
  const textProps = (field, { hint: hasHint = false } = {}) => ({
    id: id(field),
    value: draft[field],
    onChange: (event) => set(field, event.target.value),
    disabled: saving,
    'aria-invalid': errors[field] ? true : undefined,
    'aria-describedby': [hasHint && id(`${field}-hint`), errors[field] && id(`${field}-error`)]
      .filter(Boolean)
      .join(' ') || undefined,
  })

  const fieldError = (field) =>
    errors[field] ? (
      <p id={id(`${field}-error`)} className="acct-field-error">
        {errors[field]}
      </p>
    ) : null

  return (
    <form className="acct-form" onSubmit={submit} noValidate aria-busy={saving || undefined}>
      {serverError && (
        <div ref={errorBoxRef} className="acct-form__alert" role="alert" tabIndex={-1}>
          {serverError}
        </div>
      )}
      {errorCount > 0 && (
        <p className="acct-form__summary" aria-live="polite">
          {errorCount === 1 ? 'One thing to fix below.' : `${errorCount} things to fix below.`}
        </p>
      )}

      <fieldset className="acct-fieldset">
        <legend className="acct-label">Save as</legend>
        <div className="acct-chips">
          {LABELS.map((label) => (
            <label key={label} className="acct-chip">
              <input
                type="radio"
                name={`${base}-label`}
                value={label}
                checked={draft.label === label}
                disabled={saving}
                onChange={() => set('label', label)}
              />
              <span>{label}</span>
            </label>
          ))}
        </div>
        {fieldError('label')}
      </fieldset>

      <div className="acct-form__field">
        <label className="acct-label" htmlFor={id('recipient_name')}>
          Name of the person receiving
        </label>
        <input
          className="acct-input"
          type="text"
          autoComplete="shipping name"
          maxLength={LIMITS.recipient_name + 20}
          {...textProps('recipient_name')}
        />
        {fieldError('recipient_name')}
      </div>

      <div className="acct-form__field">
        <label className="acct-label" htmlFor={id('recipient_phone')}>
          Their mobile number
        </label>
        <PhoneField
          id={id('recipient_phone')}
          value={draft.recipient_phone}
          onChange={(value) => set('recipient_phone', value)}
          disabled={saving}
          invalid={Boolean(errors.recipient_phone)}
          aria-describedby={[id('recipient_phone-hint'), errors.recipient_phone && id('recipient_phone-error')]
            .filter(Boolean)
            .join(' ')}
        />
        <p id={id('recipient_phone-hint')} className="acct-hint">
          The courier rings this on the day.
        </p>
        {fieldError('recipient_phone')}
      </div>

      <div className="acct-form__field">
        <label className="acct-label" htmlFor={id('line1')}>
          Flat / house no., building
        </label>
        <input
          className="acct-input"
          type="text"
          autoComplete="shipping address-line1"
          maxLength={LIMITS.line1 + 20}
          {...textProps('line1')}
        />
        {fieldError('line1')}
      </div>

      <div className="acct-form__field">
        <label className="acct-label" htmlFor={id('line2')}>
          Street, area <span className="acct-optional">(optional)</span>
        </label>
        <input
          className="acct-input"
          type="text"
          autoComplete="shipping address-line2"
          maxLength={LIMITS.line2 + 20}
          {...textProps('line2')}
        />
        {fieldError('line2')}
      </div>

      <div className="acct-form__field">
        <label className="acct-label" htmlFor={id('landmark')}>
          Landmark <span className="acct-optional">(optional)</span>
        </label>
        <input
          className="acct-input"
          type="text"
          autoComplete="off"
          maxLength={LIMITS.landmark + 20}
          {...textProps('landmark', { hint: true })}
        />
        <p id={id('landmark-hint')} className="acct-hint">
          Something the courier can ask for, like “opposite the temple”.
        </p>
        {fieldError('landmark')}
      </div>

      <div className="acct-form__row">
        <div className="acct-form__field">
          <label className="acct-label" htmlFor={id('pincode')}>
            Pincode
          </label>
          <input
            className="acct-input acct-input--short"
            type="text"
            inputMode="numeric"
            autoComplete="shipping postal-code"
            maxLength={7}
            {...textProps('pincode', { hint: true })}
            onChange={(event) => changePincode(event.target.value)}
          />
          <p id={id('pincode-hint')} className="acct-hint" aria-live="polite">
            {hint?.estimate ? `Delivery in ${hint.estimate}.` : 'Six digits.'}
          </p>
          {fieldError('pincode')}
        </div>

        <div className="acct-form__field">
          <label className="acct-label" htmlFor={id('city')}>
            City or town
          </label>
          <input
            className="acct-input"
            type="text"
            autoComplete="shipping address-level2"
            maxLength={LIMITS.city + 20}
            {...textProps('city')}
          />
          {fieldError('city')}
        </div>
      </div>

      <div className="acct-form__field">
        <label className="acct-label" htmlFor={id('state')}>
          State or union territory
        </label>
        <select
          className="acct-input acct-select"
          autoComplete="shipping address-level1"
          {...textProps('state', { hint: true })}
          onChange={(event) => {
            set('state', event.target.value)
            setFilled(null)
          }}
        >
          <option value="">Choose…</option>
          <optgroup label="States">
            {STATES.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </optgroup>
          <optgroup label="Union territories">
            {UNION_TERRITORIES.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </optgroup>
        </select>
        <p id={id('state-hint')} className="acct-hint" aria-live="polite">
          {hint?.filled
            ? `Filled in from the pincode. Change it if that’s not right.`
            : hint?.mismatch
              ? `That pincode is usually in ${hint.mismatch}. Worth a check, but you know best.`
              : ''}
        </p>
        {fieldError('state')}
      </div>

      <div className="acct-actions acct-form__actions">
        <button type="submit" className="acct-button acct-button--primary" disabled={saving}>
          {saving ? savingLabel : submitLabel}
        </button>
        {onCancel ? (
          <button type="button" className="acct-button acct-button--quiet" onClick={onCancel} disabled={saving}>
            Cancel
          </button>
        ) : (
          <Link className="acct-button acct-button--quiet" to={cancelTo}>
            Cancel
          </Link>
        )}
      </div>
    </form>
  )
}
