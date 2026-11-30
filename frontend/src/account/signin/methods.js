/**
 * The ways a customer may sign in, decided here in code rather than by an env var.
 *
 * For now only Google: one screen that both signs in and makes an account, and
 * the mobile number is proved with a code when they order. The email and
 * password, code, sign-up and reset steps are all still built and tested
 * (flow.js); adding 'password' and 'code' back here brings them back:
 *
 *   'google'    Continue with Google
 *   'password'  an email or mobile and a password; with 'code', also making an
 *               account and resetting a forgotten password
 *   'code'      a one-time code by email or mobile
 */
export const SIGN_IN_METHODS = ['google']

/** Every way in that is built: what flow.js assumes when it is not told otherwise. */
export const ALL_SIGN_IN_METHODS = ['google', 'password', 'code']
