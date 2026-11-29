/** Plain helpers for Indian mobile numbers, kept apart from the JSX so they can be tested. */

/** Digits only, without a leading 0 or 91, at most ten. */
export function cleanIndianMobile(text) {
  let digits = String(text).replace(/\D/g, '')
  if (digits.length > 10 && digits.startsWith('91')) digits = digits.slice(2)
  if (digits.startsWith('0')) digits = digits.slice(1)
  return digits.slice(0, 10)
}

/** Whether ten digits look like an Indian mobile (starts 6–9). */
export const isIndianMobile = (digits) => /^[6-9]\d{9}$/.test(digits)
