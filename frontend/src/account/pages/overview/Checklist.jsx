import { Link } from 'react-router-dom'
import { OPEN_CONTACT_EVENT, checklist, contactChannel, isSameSection } from '../../model/checklist.js'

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
                it and moves focus there; another page is a route. An email or
                phone item also opens that contact's add-and-verify box. */}
            {isSameSection(item.href) ? (
              <a className="acct-checklist__link" href={item.href} onClick={() => openContact(item.key)}>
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

function openContact(key) {
  const channel = contactChannel(key)
  if (channel) window.dispatchEvent(new CustomEvent(OPEN_CONTACT_EVENT, { detail: channel }))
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
