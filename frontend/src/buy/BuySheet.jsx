import { useEffect, useId, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { openSignIn, useSession } from '../account/session.js'
import { useModalDialog } from '../account/signin/useModalDialog.js'
import { imageSrc } from '../lib/api.js'
import { formatPrice } from '../lib/commerce.js'
import { checkoutConfig } from './config.js'
import { buyNow, buyNowPath, payWords } from './model.js'
import OrderLink from './OrderLink.jsx'

/**
 * The two ways to buy a plant, in a sheet over its page: Buy now, which goes to
 * checkout with this plant alone (the cart is left as it is), and Order on
 * WhatsApp, the message the shop has always taken. Buy now waits for the shop to
 * say it takes orders here, and isn't offered when it doesn't.
 */
export default function BuySheet({ plant, variantId, pincode, returnFocusTo, onClose }) {
  const titleId = useId()
  const navigate = useNavigate()
  const { status } = useSession()
  const [open, setOpen] = useState(true)
  const [config, setConfig] = useState(null)
  const firstRef = useRef(null)
  const { rendered, closing, props } = useModalDialog({
    open,
    onClose: () => setOpen(false),
    returnFocusTo,
    initialFocus: firstRef,
  })

  useEffect(() => {
    let left = false
    checkoutConfig().then((answer) => !left && setConfig(answer))
    return () => {
      left = true
    }
  }, [])

  // Gone from the screen: let the page forget it.
  useEffect(() => {
    if (!open && !rendered) onClose()
  }, [open, rendered, onClose])

  if (!rendered) return null

  const here = config?.checkout_enabled
  const path = buyNowPath(buyNow(plant.slug, variantId))

  function buyHere() {
    setOpen(false)
    // A guest signs in first, and lands on checkout after.
    if (status === 'signed_out') openSignIn({ reason: `Sign in to buy ${plant.common_name}`, next: path })
    else navigate(path)
  }

  return (
    <dialog {...props} className={`buy-sheet${closing ? ' is-closing' : ''}`} aria-labelledby={titleId}>
      <header className="buy-sheet__plant">
        {plant.image?.url && (
          <img src={imageSrc(plant.image.url)} alt="" style={{ backgroundColor: plant.image.background || undefined }} />
        )}
        <div>
          <h2 id={titleId}>{plant.common_name}</h2>
          <p>
            <strong>{formatPrice(plant.price_minor, plant.currency)}</strong>
            {plant.price_note && <span> · {plant.price_note}</span>}
          </p>
        </div>
        <button type="button" className="buy-sheet__close" aria-label="Close" onClick={() => setOpen(false)}>
          ×
        </button>
      </header>

      {config === null ? (
        <div className="buy-sheet__waiting" role="status">
          <span className="visually-hidden">One moment…</span>
        </div>
      ) : (
        here && (
          <div className="buy-sheet__way">
            <button ref={firstRef} type="button" className="buy-sheet__now" onClick={buyHere}>
              Buy now
            </button>
            <p className="buy-sheet__hint">{payWords(config.provider)} Delivered to your door.</p>
          </div>
        )
      )}

      {here && <p className="buy-sheet__or">or</p>}

      <div className="buy-sheet__way">
        <OrderLink plant={plant} className="pl-cta buy-sheet__whatsapp" pincode={pincode} onOpen={() => setOpen(false)} />
        <p className="buy-sheet__hint">Your order is typed into WhatsApp for you to send.</p>
      </div>
    </dialog>
  )
}
