import { Link } from 'react-router-dom'
import { checklist, isSameSection } from '../../model/checklist.js'

/**
 * "Before your first order": what is still missing, each with a link to where it
 * is put right. Nothing at all once the account is ready, so it never nags.
 */
export default function Checklist({ profile }) {
  const list = checklist(profile)
  if (!list) return null

  return (
    <section className="acct-checklist" aria-labelledby="acct-checklist-title">
      <h2 id="acct-checklist-title" className="acct-section__title">
        Before your first order
      </h2>
      <p className="acct-section__description">
        {list.done} of {list.total} done. A courier needs these to bring your plants.
      </p>
      <ul className="acct-checklist__items">
        {list.items.map((item) => (
          <li key={item.key}>
            {/* A section on this page is a plain anchor, so the browser scrolls to
                it and moves focus there; another page is a route. */}
            {isSameSection(item.href) ? (
              <a className="acct-checklist__link" href={item.href}>
                <ItemText item={item} />
              </a>
            ) : (
              <Link className="acct-checklist__link" to={item.href}>
                <ItemText item={item} />
              </Link>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

function ItemText({ item }) {
  return (
    <>
      <span className="acct-checklist__mark" aria-hidden="true" />
      <span>
        <span className="acct-checklist__title">{item.title}</span>
        <span className="acct-checklist__why">{item.why}</span>
      </span>
      <span className="acct-checklist__arrow" aria-hidden="true">
        →
      </span>
    </>
  )
}
