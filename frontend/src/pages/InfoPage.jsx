import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import NotFound from './NotFound.jsx'
import { INFO_PAGES, UPDATED } from '../data/pages.js'
import '../styles/info.css'

/**
 * One of the shop's own pages — About, Lifetime Support, or a policy.
 *
 * There is one of these per address in App's routes, each given the key of the
 * page it should draw. All the words live in data/pages.js; this only lays them
 * out, so a policy is changed by editing a string and nothing else.
 */
export default function InfoPage({ name }) {
  const page = INFO_PAGES[name]

  useEffect(() => {
    if (!page) return
    const previous = document.title
    document.title = `${page.title} — StomatalWorld`
    // Every page of this site is the same page to the browser, so each one has to
    // put the window back as it found it when it leaves.
    return () => {
      document.title = previous
    }
  }, [page])

  // A route that names a page which no longer exists: better the "not found"
  // page than an empty frame.
  if (!page) return <NotFound kind="page" />

  return (
    <main className="page page--info">
      <div className="glow" aria-hidden="true" />

      <article className="info">
        <header className="info__head">
          <h1 className="info__title">{page.title}</h1>
          <p className="info__lede">{page.lede}</p>
          <p className="info__updated">Last updated {UPDATED}</p>
        </header>

        {page.sections.map((section, index) => (
          <section className="info__section" key={section.heading ?? index}>
            {section.heading && <h2>{section.heading}</h2>}
            {section.list && (
              <ul>
                {section.list.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            )}
            {section.paragraphs?.map((paragraph) => (
              <p key={paragraph}>{paragraph}</p>
            ))}
          </section>
        ))}

        <p className="info__back">
          <Link to="/">← Back to the plants</Link>
        </p>
      </article>
    </main>
  )
}
