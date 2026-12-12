import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { getReviewSummary } from '../../lib/api.js'

const EVERY_MS = 60_000
const EVENT = 'reviews:pending'

/** Tell the bar how many are waiting, without it having to ask. */
export const announcePending = (count) => window.dispatchEvent(new CustomEvent(EVENT, { detail: count }))

/**
 * How many reviews wait to be read, for "Reviews 2" in the bar: asked on every
 * move between pages and once a minute, and told by the Reviews page. A rejected
 * session is left to the orders' own count, which signs out.
 */
export function usePendingReviews() {
  const { pathname } = useLocation()
  const [pending, setPending] = useState(0)

  useEffect(() => {
    let stopped = false
    const check = () =>
      getReviewSummary()
        .then((counts) => !stopped && setPending(counts.pending))
        .catch(() => {})
    check()
    const timer = setInterval(check, EVERY_MS)
    return () => {
      stopped = true
      clearInterval(timer)
    }
  }, [pathname])

  useEffect(() => {
    const told = (event) => setPending(event.detail)
    window.addEventListener(EVENT, told)
    return () => window.removeEventListener(EVENT, told)
  }, [])

  return pending
}
