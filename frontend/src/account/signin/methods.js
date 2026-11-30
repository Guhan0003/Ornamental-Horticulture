/**
 * The ways a customer may sign in, decided here in code rather than by an env var.
 *
 * All three: Continue with Google on top of the sign-in and sign-up forms, then
 * an email or mobile with a password, or a one-time code. Leaving only 'google'
 * here turns the sheet into one Google screen that both signs in and makes an
 * account (flow.js, WITH_GOOGLE); that is built and tested too.
 *
 *   'google'    Continue with Google
 *   'password'  an email or mobile and a password; with 'code', also making an
 *               account and resetting a forgotten password
 *   'code'      a one-time code by email or mobile
 */
export const SIGN_IN_METHODS = ['google', 'password', 'code']

/** Every way in that is built: what flow.js assumes when it is not told otherwise. */
export const ALL_SIGN_IN_METHODS = ['google', 'password', 'code']
