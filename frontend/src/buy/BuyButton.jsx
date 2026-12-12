import { Suspense, lazy, useEffect, useRef, useState } from 'react'
import { buyAction } from '../lib/commerce.js'
import { canBuy } from './model.js'
import { checkoutConfig } from './config.js'
import OrderLink from './OrderLink.jsx'
import '../styles/buy.css'

// The choices open in a sheet of their own, fetched the first time it is wanted.
const loadSheet = () => import('./BuySheet.jsx')
const BuySheet = lazy(loadSheet)

const Bag = () => (
  <svg className="pl-cta__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
    <path d="M5.5 8.5h13l-1 11h-11l-1-11Z" />
    <path d="M9 8.5V7a3 3 0 0 1 6 0v1.5" />
  </svg>
)

/**
 * The plant page's order button. For a plant that can be bought it says "Buy" and
 * offers two ways (BuySheet): Buy now, here, or Order on WhatsApp. Anything else
 * keeps its own WhatsApp question ("Ask for the price", ...). While the shop takes
 * orders on WhatsApp only, it is the WhatsApp button it always was.
 *
 * `plant` is the plant as shown (in the size chosen); `variantId` is that size,
 * null for the default.
 */
export default function BuyButton({ plant, variantId = null, pincode, bar = false }) {
  const [open, setOpen] = useState(false)
  const [config, setConfig] = useState(null)
  const buttonRef = useRef(null)
  const whatsapp = Boolean(buyAction(plant))
  const buyable = canBuy(plant)

  // Asked when the page is quiet, so the button knows what to offer before a tap.
  useEffect(() => {
    if (!buyable) return undefined
    let left = false
    const idle = window.requestIdleCallback ?? ((run) => setTimeout(run, 600))
    idle(() => checkoutConfig().then((answer) => !left && setConfig(answer)))
    return () => {
      left = true
    }
  }, [buyable])

  const className = `pl-cta${bar ? ' pl-cta--bar' : ''}`
  const checkoutOff = config && !config.checkout_enabled
  if (!buyable || checkoutOff) return <OrderLink plant={plant} className={className} pincode={pincode} />
  // Nothing to choose between: no WhatsApp number, and the shop's answer not in yet.
  if (!whatsapp && !config) return null

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        className={`${className} pl-cta--buy`}
        aria-haspopup="dialog"
        onPointerEnter={loadSheet}
        onFocus={loadSheet}
        onClick={() => setOpen(true)}
      >
        <Bag />
        Buy
      </button>
      {open && (
        <Suspense fallback={null}>
          <BuySheet
            plant={plant}
            variantId={variantId}
            pincode={pincode}
            returnFocusTo={buttonRef}
            onClose={() => setOpen(false)}
          />
        </Suspense>
      )}
    </>
  )
}
