/**
 * Keeping keyboard focus inside the sign-in sheet.
 *
 * The sheet is a modal <dialog>, which already makes the page behind it inert.
 * What it does not do is stop Tab at its last control: browsers carry on into
 * their own address bar. This sends Tab from the last control back to the
 * first, and Shift+Tab from the first to the last, as a modal should.
 */

/** What can take focus inside a container, in order. */
export const FOCUSABLE = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  'iframe',
  '[tabindex]:not([tabindex="-1"])',
].join(',')

/**
 * Where Tab should go instead, or null to let the browser move it as usual.
 * `items` are the focusable elements in order, `active` the one with focus now.
 */
export function wrapTarget(items, active, backwards) {
  if (!items.length) return null
  const first = items[0]
  const last = items[items.length - 1]
  const index = items.indexOf(active)
  // Focus on the dialog itself, or somewhere outside it: bring it to an end.
  if (index === -1) return backwards ? last : first
  if (backwards && index === 0) return last
  if (!backwards && index === items.length - 1) return first
  return null
}
