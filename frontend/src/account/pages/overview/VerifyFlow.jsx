import { useEffect, useId, useRef, useState } from 'react'
import { confirmVerifyCode, sendVerifyCode } from '../../accountApi.js'
import CodeInput from '../../ui/CodeInput.jsx'
import PhoneField from '../../ui/PhoneField.jsx'
import {
  CODE_LENGTH,
  WORDS,
  formatWait,
  isCompleteCode,
  shownDestination,
  validateDestination,
  verifyErrorMessage,
  waitSeconds,
} from '../../model/verify.js'
import { useCountdown } from '../parts/hooks.js'

/**
 * Adding or changing an email or phone, in place under it: type the new one, get
 * a code there, type the code. Until the code is right nothing on the account
 * changes, so a stolen session can't quietly move the account to someone else.
 *
 * `current` is what the account has now (to stop a code being sent to it again);
 * `onVerified` runs once the server has put the new one on the account;
 * `initial` fills the box (an unverified one already on the account);
 * `onCancel` closes the flow.
 */
export default function VerifyFlow({ channel, current, initial = '', onVerified, onCancel }) {
  const words = WORDS[channel]
  const fieldId = useId()
  const codeId = useId()
  const messageId = useId()
  const fieldRef = useRef(null)
  const codeRef = useRef(null)

  const [step, setStep] = useState('enter')
  const [text, setText] = useState(initial)
  const [destination, setDestination] = useState(null)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [wait, startWait] = useCountdown()
  // The last code sent automatically, so a wrong one isn't sent again and again.
  const triedCode = useRef(null)

  useEffect(() => {
    ;(step === 'enter' ? fieldRef : codeRef).current?.focus()
  }, [step])

  async function send(target) {
    setBusy(true)
    setError(null)
    try {
      const sent = await sendVerifyCode(channel, target)
      setDestination(target)
      setCode('')
      triedCode.current = null
      setStep('code')
      startWait(waitSeconds({ sent }))
    } catch (failure) {
      setError(verifyErrorMessage(failure, channel))
      startWait(waitSeconds({ error: failure }))
    } finally {
      setBusy(false)
    }
  }

  function submitDestination(event) {
    event.preventDefault()
    const { value, error: problem } = validateDestination(channel, text, current)
    if (problem) {
      setError(problem)
      fieldRef.current?.focus()
      return
    }
    send(value)
  }

  async function confirm(typed) {
    if (!isCompleteCode(typed)) {
      setError(`Enter the ${CODE_LENGTH}-digit code.`)
      codeRef.current?.focus()
      return
    }
    triedCode.current = typed
    setBusy(true)
    setError(null)
    try {
      const user = await confirmVerifyCode(channel, destination, typed)
      onVerified(user)
    } catch (failure) {
      setError(verifyErrorMessage(failure, channel))
      setBusy(false)
      requestAnimationFrame(() => codeRef.current?.focus())
    }
  }

  function changeCode(value) {
    setCode(value)
    // A complete code is sent at once (it often arrives by autofill), but only
    // once: if it was wrong, the customer corrects it and presses Confirm.
    if (isCompleteCode(value) && value !== triedCode.current && !busy) confirm(value)
  }

  function startOver() {
    setStep('enter')
    setError(null)
    setCode('')
    // The wait is per address, so a different one may be sent a code at once.
    startWait(null)
  }

  const input =
    channel === 'phone' ? (
      <PhoneField
        ref={fieldRef}
        id={fieldId}
        value={text}
        onChange={setText}
        disabled={busy}
        invalid={Boolean(error)}
        aria-describedby={messageId}
      />
    ) : (
      <input
        ref={fieldRef}
        id={fieldId}
        className="acct-input"
        type="email"
        inputMode="email"
        autoComplete="email"
        spellCheck={false}
        maxLength={254}
        value={text}
        onChange={(event) => setText(event.target.value)}
        disabled={busy}
        aria-invalid={error ? true : undefined}
        aria-describedby={messageId}
      />
    )

  return (
    <div
      className="acct-verify"
      onKeyDown={(event) => {
        if (event.key === 'Escape' && !busy) {
          event.preventDefault()
          onCancel()
        }
      }}
    >
      {step === 'enter' ? (
        <form onSubmit={submitDestination} noValidate>
          <label className="acct-label" htmlFor={fieldId}>
            {current ? `New ${words.noun}` : words.field}
          </label>
          {input}
          <p className="acct-hint">
            {channel === 'phone'
              ? 'We’ll send a code on WhatsApp to check it’s yours.'
              : 'We’ll send a code there to check it’s yours.'}
          </p>
          <p id={messageId} className="acct-field-error" aria-live="polite">
            {error}
          </p>
          <div className="acct-actions">
            <button type="submit" className="acct-button acct-button--primary" disabled={busy || wait > 0}>
              {busy ? 'Sending…' : wait > 0 ? `Send code in ${formatWait(wait)}` : 'Send code'}
            </button>
            <button type="button" className="acct-button acct-button--quiet" onClick={onCancel} disabled={busy}>
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <form
          onSubmit={(event) => {
            event.preventDefault()
            confirm(code)
          }}
          noValidate
        >
          <p className="acct-hint" aria-live="polite">
            We sent a {CODE_LENGTH}-digit code{channel === 'phone' ? ' on WhatsApp' : ''} to{' '}
            <strong>{shownDestination(channel, destination)}</strong>.
          </p>
          <label className="acct-label" htmlFor={codeId}>
            Code
          </label>
          <CodeInput
            ref={codeRef}
            id={codeId}
            length={CODE_LENGTH}
            value={code}
            onChange={changeCode}
            disabled={busy}
            invalid={Boolean(error)}
            aria-describedby={messageId}
          />
          <p id={messageId} className="acct-field-error" aria-live="polite">
            {error}
          </p>
          <div className="acct-actions">
            <button type="submit" className="acct-button acct-button--primary" disabled={busy}>
              {busy ? 'Checking…' : 'Confirm'}
            </button>
            <button
              type="button"
              className="acct-button acct-button--quiet"
              onClick={() => send(destination)}
              disabled={busy || wait > 0}
            >
              {wait > 0 ? `Resend in ${formatWait(wait)}` : 'Resend code'}
            </button>
          </div>
          <div className="acct-actions">
            <button type="button" className="acct-link-button" onClick={startOver} disabled={busy}>
              Use a different {words.noun}
            </button>
            <button type="button" className="acct-link-button" onClick={onCancel} disabled={busy}>
              Cancel
            </button>
          </div>
        </form>
      )}
    </div>
  )
}
