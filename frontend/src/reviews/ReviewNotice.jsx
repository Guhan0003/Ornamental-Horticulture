import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { askWords, putOff, readPutOff, toAsk } from './model.js'
import { listReviewable } from './reviewsApi.js'
import '../styles/reviews.css'

// Pages where it would be in the way, or is already being asked.
const QUIET = ['/orders', '/checkout', '/login', '/admin']

/**
 * "How is your Peace Lily?": asked on every public page from the moment an order
 * is delivered, until the customer rates it or says not now. Loaded only for a
 * signed-in customer (AccountShell).
 */
export default function ReviewNotice() {
  const { pathname } = useLocation()
  const quiet = QUIET.some((path) => pathname === path || pathname.startsWith(`${path}/`))
  const [plants, setPlants] = useState([])
  const [later, setLater] = useState(() => readPutOff(globalThis.localStorage))

  // Asked again on coming back from the orders pages, where they may have rated one.
  useEffect(() => {
    if (quiet) return undefined
    let left = false
    listReviewable()
      .then((found) => !left && setPlants(found))
      .catch(() => {
        /* a question that can wait */
      })
    return () => {
      left = true
    }
  }, [quiet])

  const asking = toAsk(plants, later)
  if (quiet || asking.length === 0) return null
  const { title, button, to } = askWords(asking)

  return (
    <aside className="rv-notice" aria-label="Rate your plants">
      <p className="rv-notice__title">{title}</p>
      <Link className="rv-notice__go" to={to}>
        {button}
      </Link>
      <button
        type="button"
        className="rv-notice__later"
        aria-label="Not now"
        onClick={() => setLater(putOff(globalThis.localStorage, asking))}
      >
        ×
      </button>
    </aside>
  )
}
