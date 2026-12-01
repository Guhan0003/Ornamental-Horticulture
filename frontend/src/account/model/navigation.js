/**
 * Where an account page sends the customer next.
 *
 * The address form takes `?next=` so that whoever sent the customer to it (the
 * checklist today, checkout later) gets them back. Only a path on this site is
 * followed: `next` comes from the address bar, where anyone can put a link to
 * somewhere else, so "//evil.example" or "https://…" is ignored and the
 * fallback used instead.
 */
export function safeNext(next, fallback) {
  if (typeof next !== 'string' || !next.startsWith('/')) return fallback
  // "//host" and "/\host" are read by browsers as another site.
  if (next.startsWith('//') || next.startsWith('/\\')) return fallback
  // Nothing that could hide a scheme or a line break in a header.
  if (/[\s\u0000-\u001f]/.test(next)) return fallback
  return next
}

/** "Your account — StomatalWorld": every account page's window title. */
export const pageTitle = (title) => `${title} — StomatalWorld`

/**
 * Whether this is the full-page sign-in. `/login/` counts too: the host answers
 * /login with a redirect to /login/, its folder in the built site.
 */
export const isLoginPage = (pathname) => /^\/login\/?$/.test(String(pathname ?? ''))
