import { isSoldOut } from '../lib/commerce.js'
import { cart, useCartFull, useInCart } from './index.js'
import { variantOf } from './lines.js'
import '../styles/mylist.css'

const Plus = () => (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M12 5.5v13M5.5 12h13" />
  </svg>
)

const Check = () => (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="m5.5 12.5 4.2 4.2 8.8-9.4" />
  </svg>
)

/**
 * The small round button on a plant's card: a + that becomes a tick once the
 * plant is in the cart, and takes it out again when pressed a second time.
 * Always the plant's default size; a card has no size picker.
 *
 * It is a button beside the card's link, not inside it (see PlantCard).
 */
export function CardAdd({ plant }) {
  const inCart = useInCart(plant.slug)
  const full = useCartFull() && !inCart

  if (isSoldOut(plant)) return null

  const name = plant.common_name
  return (
    <button
      type="button"
      className={`card-add${inCart ? ' is-in' : ''}`}
      aria-pressed={inCart}
      aria-label={inCart ? `Remove ${name} from cart` : full ? 'Your cart is full' : `Add ${name} to cart`}
      disabled={full}
      title={full ? 'Your cart is full' : undefined}
      onClick={() => (inCart ? cart.remove({ slug: plant.slug, variant_id: null, name }) : cart.add(plant))}
    >
      {inCart ? <Check /> : <Plus />}
    </button>
  )
}

/**
 * The wider button under "Order on WhatsApp" on a plant's own page, for the
 * size chosen (`size`, null for the default).
 *
 * Once that size is in the cart this opens the cart rather than taking it out:
 * someone who has just added a plant here wants to see the cart or send it,
 * and taking a plant out is one tap in there.
 */
export function PlantAdd({ plant, size = null }) {
  const inCart = useInCart(plant.slug, variantOf(size))
  const full = useCartFull() && !inCart

  if ((size ?? plant).availability === 'sold_out') return null

  if (inCart) {
    return (
      <button type="button" className="pl-add is-in" onClick={cart.open}>
        <Check />
        In your cart · view
      </button>
    )
  }

  return (
    <button type="button" className="pl-add" disabled={full} onClick={() => cart.add(plant, size)}>
      <Plus />
      {full ? 'Your cart is full' : 'Add to cart'}
    </button>
  )
}
