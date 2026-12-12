import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { StarsShown } from './Stars.jsx'
import { reviewPath } from './model.js'
import { listReviewable } from './reviewsApi.js'
import '../styles/reviews.css'

/**
 * The stars a customer gave each plant of a delivered order, by slug: a number,
 * or null for one not rated yet. Empty until it is known. If it can't be read the
 * order page simply doesn't ask; everything else on it still works.
 */
export function useRatings(delivered) {
  const [ratings, setRatings] = useState({})
  useEffect(() => {
    if (!delivered) return undefined
    let left = false
    listReviewable()
      .then((plants) => !left && setRatings(Object.fromEntries(plants.map((plant) => [plant.plant_slug, plant.rating]))))
      .catch(() => {})
    return () => {
      left = true
    }
  }, [delivered])
  return ratings
}

/** "Rate this plant", under a plant on its delivered order; or the stars given, and Edit. */
export default function RatePlant({ orderId, slug, name, rating }) {
  // Undefined: not a plant they can rate (it has left the shop, say).
  if (rating === undefined) return null
  const to = reviewPath(orderId, slug)
  if (rating === null) {
    return (
      <Link className="rv-rate-link" to={to} aria-label={`Rate ${name}`}>
        ★ Rate this plant
      </Link>
    )
  }
  return (
    <span className="rv-rated">
      <StarsShown rating={rating} />
      <Link to={to} aria-label={`Edit your review of ${name}`}>
        Edit
      </Link>
    </span>
  )
}
