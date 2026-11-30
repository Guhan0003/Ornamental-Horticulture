/**
 * Switches decided when the site is built.
 *
 * Written as plain `import.meta.env.VITE_…` on purpose: Vite replaces exactly that
 * spelling with the literal value at build time. Reading it any other way, through
 * a variable or `?.`, defeats the replacement. Nothing tested under `node --test`
 * imports this file.
 */

/** The Google client ID for "Continue with Google". Empty hides the button. */
export const GOOGLE_CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID || ''
