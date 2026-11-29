/**
 * Switches decided when the site is built.
 *
 * Written as plain `import.meta.env.VITE_…` on purpose: Vite replaces exactly that
 * spelling with the literal value at build time, so a switched-off feature folds
 * to `false` and its code is dropped from the bundle a customer downloads (the
 * rule COMMERCE.md §4 sets: gate the build, not just the button). Reading it any
 * other way, through a variable or `?.`, defeats the replacement and ships the
 * code anyway. Nothing tested under `node --test` imports this file.
 */

/** Customer accounts: sign-in, /account, saved addresses. Off until launch. */
export const ACCOUNTS_ENABLED = import.meta.env.VITE_ACCOUNTS_ENABLED === 'true'

/** The Google client ID for "Continue with Google". Empty hides the button. */
export const GOOGLE_CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID || ''
