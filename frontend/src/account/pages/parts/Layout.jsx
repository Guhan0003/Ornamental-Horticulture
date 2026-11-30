import { forwardRef, useEffect } from 'react'
import { Link } from 'react-router-dom'

/**
 * The frame every account page sits in: the site's calm text-page look (like
 * the policy pages), a way back up, and the page's heading.
 *
 * The heading can take focus (`tabIndex=-1`) so a page can move focus to it
 * after something on it changes, such as a deleted card, without the customer
 * losing their place.
 */
export const AccountPage = forwardRef(function AccountPage(
  { title, lede, back = null, actions = null, children, wide = false },
  headingRef,
) {
  // A new page starts at the top, as the plant and order pages do; the router
  // would otherwise keep the last page's scroll.
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [])

  return (
    <main className={`page page--account${wide ? ' page--account-wide' : ''}`}>
      <div className="glow" aria-hidden="true" />
      <div className="acct">
        {back && (
          <p className="acct__back">
            <Link to={back.to}>← {back.label}</Link>
          </p>
        )}
        <header className="acct__head">
          <div className="acct__head-text">
            <h1 ref={headingRef} className="acct__title" tabIndex={-1}>
              {title}
            </h1>
            {lede && <p className="acct__lede">{lede}</p>}
          </div>
          {actions && <div className="acct__head-actions">{actions}</div>}
        </header>
        {children}
      </div>
    </main>
  )
})

/** One titled part of a page. `id` lets a link (the checklist's) land on it. */
export function Section({ id, title, description, children, className = '' }) {
  const headingId = id ? `${id}-title` : undefined
  return (
    <section id={id} className={`acct-section ${className}`} aria-labelledby={headingId}>
      <h2 id={headingId} className="acct-section__title">
        {title}
      </h2>
      {description && <p className="acct-section__description">{description}</p>}
      {children}
    </section>
  )
}

/** Grey shapes where text is coming, sized like it, so nothing jumps when it lands. */
export function Skeleton({ lines = 3, label = 'Loading…' }) {
  return (
    <div className="acct-skeleton" role="status" aria-live="polite">
      <span className="visually-hidden">{label}</span>
      {Array.from({ length: lines }, (_, index) => (
        <span key={index} className="acct-skeleton__line" aria-hidden="true" />
      ))}
    </div>
  )
}

/** A load that failed, with its reason and a way to try again. */
export function LoadError({ error, onRetry, what = 'this' }) {
  return (
    <div className="acct-error" role="alert">
      <p className="acct-error__text">
        We couldn’t load {what}. {error?.message || 'Please try again.'}
      </p>
      <button type="button" className="acct-button acct-button--quiet" onClick={() => onRetry()}>
        Try again
      </button>
    </div>
  )
}
