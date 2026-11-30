import '../../styles/account-ui.css'
import { forwardRef } from 'react'

/**
 * The box a one-time code is typed into.
 *
 * One field, not six little boxes: it lets the phone offer the code from WhatsApp or
 * the email straight above the keyboard (`autocomplete="one-time-code"`), and a
 * pasted code with spaces or a dash still lands whole. Only digits are kept.
 */
const CodeInput = forwardRef(function CodeInput(
  { value, onChange, length = 6, id, disabled = false, invalid = false, ...rest },
  ref,
) {
  return (
    <input
      ref={ref}
      id={id}
      className="code-input"
      type="text"
      inputMode="numeric"
      autoComplete="one-time-code"
      pattern={`[0-9]{${length}}`}
      maxLength={length}
      spellCheck={false}
      disabled={disabled}
      aria-invalid={invalid || undefined}
      value={value}
      onChange={(event) => onChange(event.target.value.replace(/\D/g, '').slice(0, length))}
      {...rest}
    />
  )
})

export default CodeInput
