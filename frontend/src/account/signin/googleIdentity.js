/**
 * Google Identity Services, the script behind "Continue with Google".
 *
 * Nobody downloads it until a sign-in screen with the button is opened: the
 * script tag goes in on first use, and everyone who asks while it is on its way
 * shares the one promise. If it fails (blocked, offline, too slow), the promise
 * is forgotten so the next attempt can try again from scratch.
 *
 * Google warns when `initialize` is called more than once, so it is called once
 * for the page, with a callback that hands the credential to whichever button
 * is showing now.
 */

export const GSI_SRC = 'https://accounts.google.com/gsi/client'

/** Long enough for a slow phone connection; after that we stop waiting and say so. */
export const LOAD_TIMEOUT_MS = 15000

let loading = null
let initializedFor = null
let handler = null

const idOf = (win) => win?.google?.accounts?.id

/**
 * Resolves `google.accounts.id` once the script has run.
 * `doc`, `win` and `timeoutMs` are there for the tests.
 */
export function loadGoogleIdentity({ doc = globalThis.document, win = globalThis, timeoutMs = LOAD_TIMEOUT_MS } = {}) {
  const ready = idOf(win)
  if (ready) return Promise.resolve(ready)
  if (loading) return loading

  loading = new Promise((resolve, reject) => {
    const script = doc.createElement('script')
    let settled = false

    const finish = (error) => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      script.onload = script.onerror = null
      if (error) {
        // Take the dead tag out and forget the promise, so a later try starts clean.
        script.remove?.()
        loading = null
        reject(error)
        return
      }
      resolve(idOf(win))
    }

    const timer = setTimeout(() => finish(new Error('Google sign-in took too long to load.')), timeoutMs)
    script.onload = () =>
      idOf(win) ? finish() : finish(new Error('Google sign-in loaded, but did not start.'))
    script.onerror = () => finish(new Error('Google sign-in could not be loaded.'))
    script.src = GSI_SRC
    script.async = true
    doc.head.appendChild(script)
  })
  return loading
}

/** Set Google up for this client ID, once for the page. */
export function initializeGoogle(id, clientId) {
  if (initializedFor === clientId) return
  id.initialize({
    client_id: clientId,
    callback: (response) => handler?.(response?.credential),
    // A popup keeps the customer on this page, in the middle of what they were doing.
    ux_mode: 'popup',
    use_fedcm_for_prompt: true,
    auto_select: false,
  })
  initializedFor = clientId
}

/** Send the next credential to `fn`. Returns a function that stops it. */
export function setCredentialHandler(fn) {
  handler = fn
  return () => {
    if (handler === fn) handler = null
  }
}

/** Google draws its button between 200 and 400 pixels wide. */
export const buttonWidth = (available) => Math.round(Math.min(400, Math.max(200, Number(available) || 0)))

/**
 * Whether the surface the button sits on is dark, from its computed
 * `color-scheme` ("light", "dark", "light dark", "normal") and, for a page that
 * accepts both, the system setting.
 */
export function isDarkScheme(colorScheme, systemDark = false) {
  const words = String(colorScheme || '').split(/\s+/)
  if (!words.includes('dark')) return false
  return !words.includes('light') || systemDark
}

/** The options for `renderButton`: a pill like the site's own buttons, in the page's scheme. */
export function buttonOptions({ dark = false, width } = {}) {
  return {
    type: 'standard',
    theme: dark ? 'filled_black' : 'outline',
    size: 'large',
    text: 'continue_with',
    shape: 'pill',
    logo_alignment: 'left',
    width: buttonWidth(width),
  }
}

/** Tests only. */
export function resetForTests() {
  loading = null
  initializedFor = null
  handler = null
}
