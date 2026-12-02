/**
 * PayU's hosted checkout. The browser posts the fields the server signed.
 * Razorpay's script is a different file, loaded only when that provider is
 * the one the shop selected.
 */

export function submitPayu(action, fields) {
  const form = document.createElement('form')
  form.method = 'POST'
  form.action = action
  form.acceptCharset = 'UTF-8'
  for (const [name, value] of Object.entries(fields)) {
    const input = document.createElement('input')
    input.type = 'hidden'
    input.name = name
    input.value = value == null ? '' : String(value)
    form.append(input)
  }
  document.body.append(form)
  form.submit()
}

/**
 * Start the payment and hand it to the provider the server named.
 * `accountApi` is loaded here, not with the cart, so a guest who never pays
 * does not download it.
 */
export async function pay(provider) {
  const api = await import('../account/accountApi.js')
  const started = await api.startPayment()
  if (provider === 'payu') {
    submitPayu(started.action, started.fields)
    return started
  }
  const { openRazorpay } = await import('./razorpay.js')
  await openRazorpay(started, {
    onPaid: async (response) => {
      await api.confirmRazorpayPayment({
        razorpay_order_id: response.razorpay_order_id,
        razorpay_payment_id: response.razorpay_payment_id,
        razorpay_signature: response.razorpay_signature,
      })
      window.location.assign(`/payment/${started.receipt}`)
    },
  })
  return started
}
