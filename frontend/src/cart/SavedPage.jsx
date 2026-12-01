import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { openSignIn } from '../account/session.js'
import { PlantCard } from '../components/Catalogue.jsx'
import Leaf from '../components/Leaf.jsx'
import * as api from '../lib/api.js'
import { saved, useSaved } from './index.js'
import '../styles/saved.css'

/**
 * /saved: the plants a shopper hearted, newest first, as cards they can open,
 * add to the cart or un-heart.
 *
 * A guest's are kept on this phone as addresses only, and drawn from the shop's
 * plant list; a signed-in customer's come from the server with their price and
 * stock now. Its own chunk, loaded when the page is opened.
 *
 * The address is reserved on the server (RESERVED_SLUGS), so no plant can take it.
 */
export default function SavedPage() {
  const { items, mode, status } = useSaved()
  const [plants, setPlants] = useState(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const previous = document.title
    document.title = 'Saved plants — StomatalWorld'
    // One person's list is not something for a search engine to list.
    const robots = document.createElement('meta')
    robots.name = 'robots'
    robots.content = 'noindex'
    document.head.appendChild(robots)
    window.scrollTo(0, 0)
    return () => {
      document.title = previous
      robots.remove()
    }
  }, [])

  // A signed-in customer's list is read again, for today's prices; a guest's is
  // looked up in the shop's plant list, which also forgets plants no longer sold.
  useEffect(() => {
    if (mode === 'account') {
      saved.reload()
      return
    }
    let cancelled = false
    api
      .listPlants()
      .then((list) => {
        if (cancelled) return
        setPlants(list)
        saved.prune(list)
      })
      .catch(() => !cancelled && setFailed(true))
    return () => {
      cancelled = true
    }
  }, [mode])

  const cards = useMemo(() => {
    if (mode === 'account') return items
    if (!plants) return null
    const bySlug = new Map(plants.map((plant) => [plant.slug, plant]))
    return items.map((item) => bySlug.get(item.slug)).filter(Boolean)
  }, [items, mode, plants])

  const loading = cards === null || (mode === 'account' && status === 'loading' && items.length === 0)

  return (
    <main className="saved-page">
      <Link to="/" className="saved-page__brand">
        <Leaf className="saved-page__leaf" />
        StomatalWorld
      </Link>

      <h1 className="saved-page__title">Saved plants</h1>
      {mode !== 'account' && (
        <p className="saved-page__sub">
          Saved on this phone.{' '}
          <button type="button" className="saved-page__link" onClick={() => openSignIn({ reason: 'Sign in to keep your saved plants on your account' })}>
            Sign in
          </button>{' '}
          to keep them on your account.
        </p>
      )}

      {failed && mode !== 'account' ? (
        <p className="saved-page__empty">The connection dropped while loading the plants. Please try again.</p>
      ) : loading ? (
        <p className="saved-page__empty" role="status">
          Loading…
        </p>
      ) : cards.length === 0 ? (
        <p className="saved-page__empty">
          Nothing saved yet. Tap the ♡ on any plant to keep it here. <Link to="/">Browse the plants</Link>
        </p>
      ) : (
        <ul className="shop__grid saved-page__grid">
          {cards.map((plant) => (
            <li key={plant.slug}>
              <PlantCard plant={plant} />
            </li>
          ))}
        </ul>
      )}
    </main>
  )
}
