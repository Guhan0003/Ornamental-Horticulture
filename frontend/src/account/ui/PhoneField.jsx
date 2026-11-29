import '../../styles/account-ui.css'
import { forwardRef } from 'react'
import { cleanIndianMobile } from './phoneDigits.js'

/**
 * An Indian mobile number: a fixed +91 and ten digits.
 *
 * The value passed up is just the digits the customer typed (spaces and a
 * leading 0 removed), at most ten; the server normalises and checks it, so this
 * only stops obvious mistakes and keeps the right keyboard up.
 */
const PhoneField = forwardRef(function PhoneField(
  { value, onChange, id, disabled = false, invalid = false, ...rest },
  ref,
) {
  return (
    <span className="phone-field" data-invalid={invalid || undefined}>
      <span className="phone-field__prefix" aria-hidden="true">
        +91
      </span>
      <input
        ref={ref}
        id={id}
        type="tel"
        inputMode="numeric"
        autoComplete="tel-national"
        maxLength={11}
        disabled={disabled}
        aria-invalid={invalid || undefined}
        value={value}
        onChange={(event) => onChange(cleanIndianMobile(event.target.value))}
        {...rest}
      />
    </span>
  )
})

export { cleanIndianMobile, isIndianMobile } from './phoneDigits.js'
export default PhoneField
