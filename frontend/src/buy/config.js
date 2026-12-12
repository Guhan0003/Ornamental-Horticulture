/**
 * Whether the shop takes orders here, asked once per visit and shared: the Buy
 * button reads it to decide whether to offer Buy now. `{checkout_enabled, provider}`.
 * If it can't be had, the answer is "WhatsApp only", which is what the shop did
 * before it took orders here.
 */
import { getPaymentConfig } from '../lib/api.js'

const OFF = Object.freeze({ checkout_enabled: false, provider: 'none' })
let asked = null

export function checkoutConfig() {
  asked ??= getPaymentConfig().catch(() => {
    // Try again next time rather than remember a dropped connection.
    asked = null
    return OFF
  })
  return asked
}
