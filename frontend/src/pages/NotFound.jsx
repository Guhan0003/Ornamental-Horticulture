import { useEffect } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import Icon from '../components/Icon.jsx'
import Leaf from '../components/Leaf.jsx'
import '../styles/notfound.css'

/**
 * The page for an address the shop has nothing at: a mistyped URL, a plant that
 * is no longer published, an old link from a message.
 *
 * It is a dead end by definition, so the one thing it owes the visitor is a way
 * back into the shop. The home button is the page's loudest element, and the
 * address they landed on is shown so a typo is obvious at a glance.
 *
 * Three routes end here, and each says something a little different:
 *   'plant' — PlantPage, when the API answers 404 for /<slug>
 *   'page'  — InfoPage, for a policy page that has no words written for it
 *   default — App's catch-all, for any other address
 */
export default function NotFound({ kind = 'address' }) {
  const { pathname, key } = useLocation()
  const navigate = useNavigate()

  useEffect(() => {
    const previous = document.title
    document.title = 'Page not found — StomatalWorld'
    // An address with nothing at it is not something to put in a search index.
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

  // 'default' is the first entry of this browsing session: there is nothing
  // behind it to go back to, so the button would only reload the dead address.
  const canGoBack = key !== 'default'

  return (
    <main className="page">
      <section className="card nf">
        <Leaf />
        <p className="brand nf__code">404</p>
        <h1 className="title">Page not found</h1>
        <p className="lede">{LEDE[kind] ?? LEDE.address}</p>

        {pathname !== '/' && (
          <p className="nf__path" title={pathname}>
            {pathname}
          </p>
        )}

        <div className="nf__actions">
          <Link className="nf__home" to="/">
            <Icon name="home" className="nf__home-icon" />
            Go to the homepage
          </Link>
          {canGoBack && (
            <button type="button" className="nf__back" onClick={() => navigate(-1)}>
              Go back
            </button>
          )}
        </div>

        <p className="nf__hint">Every plant we sell is on the homepage, with its price.</p>
      </section>
    </main>
  )
}

const LEDE = {
  address:
    'There is nothing at this address. It may have been typed a little differently, or the link that brought you here may be out of date.',
  plant:
    'That code doesn’t point to a plant we know about — it may have been taken off the shop, or not be published yet.',
  page: 'That page isn’t here. It may have been renamed, or the link may be out of date.',
}
