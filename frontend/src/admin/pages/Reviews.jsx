import { useCallback, useEffect, useRef, useState } from 'react'
import * as api from '../../lib/api.js'
import { useAuth } from '../AuthContext.jsx'
import ReviewCard from '../reviews/ReviewCard.jsx'
import { LISTS, appended, decidedText, listFor, moved } from '../reviews/model.js'
import { announcePending } from '../reviews/usePendingReviews.js'
import '../reviews/reviews.css'

// How often the open page looks for new reviews.
const LOOK_EVERY_MS = 30_000

/**
 * What customers said, for the shop to read: publish each one, or hide it. Every
 * review starts hidden in Waiting. Publishing one records that it may be shown;
 * the shop's pages don't show reviews yet.
 */
export default function Reviews() {
  const { signOut } = useAuth()
  const [status, setStatus] = useState(LISTS[0].status)
  const [list, setList] = useState(null)
  const [counts, setCounts] = useState(null)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(null)
  const [refused, setRefused] = useState({})
  // Which request is the newest: an answer to an older one is dropped.
  const latest = useRef(0)

  const failed = useCallback(
    (err) => {
      if (err.status === 401) signOut()
      else setError(err.message)
    },
    [signOut],
  )

  const showCounts = useCallback((fresh) => {
    setCounts(fresh)
    announcePending(fresh.pending)
  }, [])

  const load = useCallback(
    async ({ quiet = false } = {}) => {
      const ticket = ++latest.current
      if (!quiet) setList(null)
      try {
        const [page, fresh] = await Promise.all([api.listReviews({ status }), api.getReviewSummary()])
        if (ticket !== latest.current) return
        setList(page)
        showCounts(fresh)
        setError('')
      } catch (err) {
        if (ticket === latest.current && !quiet) failed(err)
      }
    },
    [status, failed, showCounts],
  )

  useEffect(() => {
    load()
  }, [load])

  // Look again now and then, but only redraw the list when there is something new,
  // so it never moves under a thumb about to press Publish.
  const waiting = counts?.pending
  useEffect(() => {
    const timer = setInterval(() => {
      api
        .getReviewSummary()
        .then((fresh) => {
          if (fresh.pending > (waiting ?? 0) && status === 'pending') load({ quiet: true })
          else showCounts(fresh)
        })
        .catch(() => {})
    }, LOOK_EVERY_MS)
    return () => clearInterval(timer)
  }, [waiting, status, load, showCounts])

  async function loadMore() {
    setBusy('more')
    try {
      const page = await api.listReviews({ status, cursor: list.next_cursor })
      setList((now) => ({ items: appended(now.items, page.items), next_cursor: page.next_cursor }))
    } catch (err) {
      failed(err)
    }
    setBusy(null)
  }

  async function decide(review, to) {
    setBusy(review.id)
    setMessage('')
    setRefused({})
    try {
      const after = await api.decideReview(review.id, to, review.revision)
      setList((now) => ({ ...now, items: now.items.filter((other) => other.id !== review.id) }))
      const next = moved(counts, review.status, after.status)
      if (next) showCounts(next)
      setMessage(decidedText(after))
    } catch (err) {
      if (err.status === 409 || err.status === 404) {
        // The customer changed it meanwhile: show what it says now, and why nothing was done.
        await load({ quiet: true })
        setRefused({ [review.id]: err.message })
      } else if (err.status === 401) signOut()
      else setRefused({ [review.id]: err.message })
    }
    setBusy(null)
  }

  const { empty, hint } = listFor(status)

  return (
    <>
      <div className="admin__head">
        <div>
          <h1>Reviews</h1>
          <p className="admin__sub">Only you can see these. Published reviews aren’t on the plant pages yet.</p>
        </div>
      </div>

      <div className="rva-lists" role="group" aria-label="Which reviews">
        {LISTS.map((option) => (
          <button
            key={option.status}
            type="button"
            className="rva-lists__button"
            aria-pressed={option.status === status}
            onClick={() => {
              setStatus(option.status)
              setMessage('')
              setRefused({})
            }}
          >
            {option.label}
            {counts?.[option.status] > 0 && <span className="rva-lists__count">{counts[option.status]}</span>}
          </button>
        ))}
      </div>

      <p className="rva-message" role="status">
        {message}
      </p>
      {error && (
        <p className="form__error" role="alert">
          {error}{' '}
          <button type="button" className="ord-linkbtn" onClick={() => load()}>
            Try again
          </button>
        </p>
      )}

      {!list ? (
        !error && <div className="admin-loading">Loading reviews…</div>
      ) : list.items.length === 0 ? (
        <div className="admin-empty">
          <h2>{empty}</h2>
          <p>{hint}</p>
        </div>
      ) : (
        <div className="rva-cards">
          {list.items.map((review) => (
            <ReviewCard key={review.id} review={review} busy={busy === review.id} error={refused[review.id]} onDecide={decide} />
          ))}
          {list.next_cursor && (
            <button type="button" className="btn btn--ghost" onClick={loadMore} disabled={busy === 'more'}>
              {busy === 'more' ? 'Loading…' : 'Load more'}
            </button>
          )}
        </div>
      )}
    </>
  )
}
