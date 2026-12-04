/**
 * PayU's hosted page. The server signs the form (the hash is one of its
 * fields); the browser only posts it, so the salt never comes here, and the
 * card, UPI or netbanking details are typed on PayU's page, never on ours.
 *
 * PayU then posts the browser back to the API (/payments/payu/return), which
 * checks the hash and sends it on to the order's page.
 *
 * The shop's Content-Security-Policy allows this post. form-action lists
 * the PayU hosts with a trailing slash (customHttp.yml): a host on its own
 * matches only that host's root, and Chrome then blocks /_payment.
 */
// After the browser has left for PayU. Back and refresh read this and ask
// PayU what happened, instead of offering a second payment straight away.
const leftKey = (id) => `stomatalworld.payu-left.${id}`

export function markPayuLeft(id) {
  try {
    sessionStorage.setItem(leftKey(id), String(Date.now()))
  } catch {
    /* private mode: the order page still asks PayU when it is opened */
  }
}

export function payuLeftAt(id) {
  try {
    const at = Number(sessionStorage.getItem(leftKey(id)))
    return Number.isFinite(at) && at > 0 ? at : null
  } catch {
    return null
  }
}

export function clearPayuLeft(id) {
  try {
    sessionStorage.removeItem(leftKey(id))
  } catch {
    /* already gone */
  }
}

// How long a returned customer is checked with PayU: every 5 seconds, 3 minutes.
export const PAYU_WATCH_EVERY_MS = 5000
export const PAYU_WATCH_LOOKS = 36

export function submitPayu(action, fields, doc = document) {
  const form = doc.createElement('form')
  form.method = 'POST'
  form.action = action
  form.acceptCharset = 'UTF-8'
  for (const [name, value] of Object.entries(fields)) {
    const input = doc.createElement('input')
    input.type = 'hidden'
    input.name = name
    input.value = value == null ? '' : String(value)
    form.append(input)
  }
  doc.body.append(form)
  form.submit()
  return form
}
