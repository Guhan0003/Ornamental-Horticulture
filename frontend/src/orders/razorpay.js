/**
 * Razorpay Standard Checkout. Loaded only when the shop's provider is razorpay,
 * and the script itself is added only then: a PayU checkout never asks for it.
 */

function loadCheckout() {
  if (window.Razorpay) return Promise.resolve(window.Razorpay)
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = 'https://checkout.razorpay.com/v1/checkout.js'
    script.async = true
    script.onload = () => resolve(window.Razorpay)
    script.onerror = () => reject(new Error('The payment window could not be opened. Nothing was charged.'))
    document.body.append(script)
  })
}

/**
 * Open checkout.js for an order the server already created.
 * `onPaid` is given Razorpay's three fields; the caller sends them back to be checked.
 */
export async function openRazorpay(started, { onPaid }) {
  const Razorpay = await loadCheckout()
  const checkout = new Razorpay({
    key: started.key_id,
    order_id: started.order_id,
    amount: started.amount_minor,
    currency: started.currency,
    name: 'StomatalWorld',
    description: 'Plants',
    handler: onPaid,
  })
  checkout.open()
}
