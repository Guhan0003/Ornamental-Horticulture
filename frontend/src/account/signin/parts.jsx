import { forwardRef, useState } from 'react'

/**
 * A heading at whatever level the flow sits at: h2 inside the sheet, h1 on the
 * /login page. Focusable from script only, so a step can move focus to it.
 */
export const Heading = forwardRef(function Heading({ level = 2, children, ...rest }, ref) {
  const Tag = level === 1 ? 'h1' : 'h2'
  return (
    <Tag ref={ref} className="signin-title" tabIndex={-1} {...rest}>
      {children}
    </Tag>
  )
})

/**
 * A line that a screen reader reads out when it changes: an error, or a quiet
 * status. It is always in the page, empty when there is nothing to say, because
 * a live region added along with its words is often not read at all.
 */
export function Message({ id, tone = 'error', children }) {
  return (
    <p id={id} className={`signin-message signin-message--${tone}`} aria-live="polite">
      {children || null}
    </p>
  )
}

/** The ids an input is described by, skipping the ones not in use. */
export const describedBy = (...ids) => ids.filter(Boolean).join(' ') || undefined

/**
 * The agreement a new account needs: the Terms and the Privacy Policy, each
 * opening in a new tab so the form is not lost.
 */
export const TermsCheck = forwardRef(function TermsCheck({ id, checked, onChange, invalid, errorId }, ref) {
  return (
    <div className="signin-check">
      <input
        ref={ref}
        id={id}
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        aria-invalid={invalid ? true : undefined}
        aria-describedby={errorId}
        aria-required="true"
      />
      <label htmlFor={id}>
        I agree to the{' '}
        <a href="/terms" target="_blank" rel="noopener noreferrer">
          Terms<span className="visually-hidden"> (opens in a new tab)</span>
        </a>{' '}
        and the{' '}
        <a href="/privacy" target="_blank" rel="noopener noreferrer">
          Privacy Policy<span className="visually-hidden"> (opens in a new tab)</span>
        </a>
      </label>
    </div>
  )
})

/**
 * A password box with a button to show what was typed: on a phone keyboard a
 * hidden password is easy to get wrong. The button keeps one name, "Show
 * password", and says whether it is on with aria-pressed.
 */
export const PasswordField = forwardRef(function PasswordField(
  { id, value, onChange, autoComplete, invalid = false, readOnly = false, describedBy: described, maxLength = 128 },
  ref,
) {
  const [shown, setShown] = useState(false)
  return (
    <span className="signin-password" data-invalid={invalid || undefined}>
      <input
        ref={ref}
        id={id}
        type={shown ? 'text' : 'password'}
        autoComplete={autoComplete}
        autoCapitalize="none"
        autoCorrect="off"
        spellCheck={false}
        maxLength={maxLength}
        readOnly={readOnly}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={invalid || undefined}
        aria-describedby={described}
      />
      <button
        type="button"
        className="signin-password__toggle"
        aria-label="Show password"
        aria-pressed={shown}
        aria-controls={id}
        onClick={() => setShown((on) => !on)}
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z" />
          <circle cx="12" cy="12" r="3" />
          {shown && <path d="M4 4l16 16" />}
        </svg>
      </button>
    </span>
  )
})

/** A word that switches to another way in: "Create an account", "Forgot password?". */
export function SwitchLink({ onClick, disabled, children, ...rest }) {
  return (
    <button type="button" className="signin-link" aria-disabled={disabled || undefined} onClick={onClick} {...rest}>
      {children}
    </button>
  )
}
