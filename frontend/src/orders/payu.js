/**
 * PayU's hosted page. The server signs the form (the hash is one of its
 * fields); the browser only posts it, so the salt never comes here, and the
 * card, UPI or netbanking details are typed on PayU's page, never on ours.
 *
 * PayU then posts the browser back to the API (/payments/payu/return), which
 * checks the hash and sends it on to the order's page.
 *
 * The shop's Content-Security-Policy allows this post (form-action lists
 * test.payu.in and secure.payu.in in customHttp.yml).
 */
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
