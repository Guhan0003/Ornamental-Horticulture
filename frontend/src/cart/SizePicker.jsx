import { useId } from 'react'
import { formatPrice } from '../lib/commerce.js'
import '../styles/sizes.css'

/**
 * Choose a size: "6-inch pot ₹399", "8-inch pot ₹599".
 *
 * HIDDEN TODAY, ON PURPOSE. The plant page renders this only when the plant's
 * sizes (read live by useSizes.js) number two or more. Every plant has one
 * default size for now, so nobody sees it; when the dashboard gives a plant a
 * second size, the picker appears on that plant's page by itself, and the size
 * chosen is the one "Add to cart" adds and the price shown above it.
 *
 * Loaded lazily by the plant page, so the shop's first download carries none of
 * it until some plant has sizes.
 *
 * A group of radio buttons drawn as pills: one choice from a few, reachable with
 * the arrow keys, and announced as "Size, 6-inch pot ₹399, 1 of 2".
 */
export default function SizePicker({ sizes, value, onChange }) {
  const name = useId()

  return (
    <fieldset className="pl-sizes">
      <legend className="pl-sizes__legend">Size</legend>
      <div className="pl-sizes__options">
        {sizes.map((size) => {
          const sold = size.availability === 'sold_out'
          return (
            <label key={size.id} className={`pl-size${sold ? ' is-sold' : ''}`}>
              <input
                type="radio"
                name={name}
                value={size.id}
                checked={value?.id === size.id}
                onChange={() => onChange(size)}
              />
              <span className="pl-size__label">{size.label || 'Standard'}</span>
              <span className="pl-size__price">
                {sold
                  ? 'Sold out'
                  : size.price_minor == null
                    ? 'Price on request'
                    : formatPrice(size.price_minor, size.currency)}
              </span>
            </label>
          )
        })}
      </div>
    </fieldset>
  )
}
