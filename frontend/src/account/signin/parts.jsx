import { forwardRef } from 'react'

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
