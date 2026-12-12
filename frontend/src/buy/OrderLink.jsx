import { Glyph } from '../components/ContactButton.jsx'
import { recordTap } from '../lib/api.js'
import { buyAction } from '../lib/commerce.js'
import { pagePath } from '../lib/paths.js'

/**
 * The link to the shop's WhatsApp, already naming the plant, its price and where
 * it is going. Its words follow the plant: "Order on WhatsApp", "Ask for the
 * price", "Check availability" or "Ask when it's back".
 */
export default function OrderLink({ plant, className, pincode, onOpen }) {
  const action = buyAction(plant, `${window.location.origin}${pagePath(plant.slug)}`, pincode)
  if (!action) return null

  return (
    <a
      className={className}
      href={action.href}
      target="_blank"
      rel="noreferrer"
      // Whatever the button says, pressing it is a customer reaching out about
      // this plant, and the dashboard counts that.
      onClick={() => {
        recordTap(plant.slug)
        onOpen?.()
      }}
    >
      <Glyph name="whatsapp" className="pl-cta__icon" />
      {action.label}
    </a>
  )
}
