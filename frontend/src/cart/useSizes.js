import { useEffect, useState } from 'react'
import { defaultSize, hasChoice, readSizes } from './sizes.js'

/**
 * A plant page's choice of size.
 *
 * The page is drawn at once with the plant's own (default) price; the sizes
 * arrive a moment later, and only if there are two or more does the page get a
 * size picker. Today every plant has one size, so `size` stays null and the
 * page, the cart and the message are exactly as before sizes existed. When the
 * dashboard gives a plant a second size, the picker appears by itself.
 *
 * Returns `{ sizes, size, choose }`: every size when there is a choice (else
 * []), the one chosen (null when there is no choice: the plant's default), and
 * a way to choose another.
 */
export function useSizes(plant) {
  const slug = plant.slug
  const [state, setState] = useState({ slug, sizes: [], chosen: null })

  useEffect(() => {
    let live = true
    readSizes(slug).then((sizes) => {
      if (live) setState({ slug, sizes, chosen: defaultSize(sizes) })
    })
    return () => {
      live = false
    }
  }, [slug])

  // A different plant's answer (the page moved on) counts as no answer yet.
  const sizes = state.slug === slug && hasChoice(state.sizes) ? state.sizes : []
  return {
    sizes,
    size: sizes.length > 0 ? state.chosen : null,
    choose: (size) => setState((current) => ({ ...current, chosen: size })),
  }
}

/**
 * The plant as it reads in the chosen size: that size's price, note and stock,
 * and its name in the WhatsApp message ("Peace lily (8-inch pot)").
 */
export function inSize(plant, size) {
  if (!size || size.is_default) return plant
  return {
    ...plant,
    common_name: size.label ? `${plant.common_name} (${size.label})` : plant.common_name,
    price_minor: size.price_minor,
    original_price_minor: size.original_price_minor,
    price_note: size.price_note,
    availability: size.availability,
  }
}
