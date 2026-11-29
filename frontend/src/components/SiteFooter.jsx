import { Link, useLocation } from 'react-router-dom'
import Icon from './Icon.jsx'
import Leaf from './Leaf.jsx'
import PhotoLine from './PhotoLine.jsx'
import { Glyph } from './ContactButton.jsx'
import { BLURB, FOOTER_LINKS, PROMISES, SUPPORT_HOURS } from '../data/pages.js'
import { digitsOf } from '../lib/contact.js'
import { useContact } from '../lib/contactStore.js'
import { realPhotoAction } from '../lib/commerce.js'
import '../styles/footer.css'

/**
 * The bottom of every public page: the three promises, who we are, the pages a
 * customer may want to read before buying, and how to reach us.
 *
 * The contact details are the same ones the round button uses, so they are
 * edited once on the dashboard's Settings page and change in both places. A
 * detail saved empty is simply not shown, which is how a shop with no Instagram
 * ends up with no Instagram link rather than a dead one.
 *
 * Facebook and YouTube are read the same way but have nowhere to be set yet, so
 * they stay out of the footer until there is a page to point at. Put a link in
 * data/contact.js and the icon appears.
 */
export default function SiteFooter() {
  const contact = useContact()
  const location = useLocation()

  // The dashboard is a work tool and has its own chrome.
  if (location.pathname.startsWith('/admin')) return null

  const socials = socialLinks(contact)
  const details = contactLines(contact)

  return (
    <footer className="site-footer">
      <ul className="site-footer__promises">
        {PROMISES.map((promise) => (
          <li key={promise.key}>
            <Link className="promise" to={promise.to}>
              <Icon name={promise.icon} className="promise__icon" />
              <span className="promise__text">
                <strong>{promise.title}</strong>
                <small>{promise.note}</small>
              </span>
            </Link>
          </li>
        ))}
      </ul>

      <div className="site-footer__cols">
        <section className="site-footer__brand">
          <Link className="site-footer__mark" to="/">
            <Leaf className="site-footer__leaf" />
            <span>{contact.name}</span>
          </Link>
          <p className="site-footer__blurb">{BLURB}</p>

          {socials.length > 0 && (
            <ul className="site-footer__socials">
              {socials.map((social) => (
                <li key={social.key}>
                  <a
                    href={social.href}
                    target="_blank"
                    rel="noreferrer"
                    aria-label={social.label}
                    title={social.label}
                  >
                    <Glyph name={social.key} />
                  </a>
                </li>
              ))}
            </ul>
          )}
        </section>

        <nav className="site-footer__col" aria-label="Useful links">
          <h2>Useful Links</h2>
          <ul>
            {FOOTER_LINKS.map((link) => (
              <li key={link.to}>
                <Link to={link.to}>{link.label}</Link>
              </li>
            ))}
          </ul>
        </nav>

        <section className="site-footer__col">
          <h2>Contact Us</h2>
          <ul>
            {details.map((detail) => (
              <li key={detail.key}>
                <span className="site-footer__label">{detail.label}</span>{' '}
                {detail.href ? (
                  <a
                    href={detail.href}
                    {...(detail.external ? { target: '_blank', rel: 'noreferrer' } : {})}
                  >
                    {detail.value}
                  </a>
                ) : (
                  <span>{detail.value}</span>
                )}
              </li>
            ))}
          </ul>
        </section>
      </div>

      <div className="site-footer__legal">
        <PhotoLine className="site-footer__photos" action={realPhotoAction(null)} />
        <small>
          © {new Date().getFullYear()} {contact.name}
        </small>
      </div>
    </footer>
  )
}

/** The social icons to show. Anything without a value is left out. */
export function socialLinks(details) {
  const list = []

  if (details.instagram) {
    const handle = details.instagram.replace(/^@/, '')
    list.push({
      key: 'instagram',
      label: `${handle} on Instagram`,
      href: `https://instagram.com/${encodeURIComponent(handle)}`,
    })
  }

  if (details.whatsapp) {
    const message = details.whatsappMessage
    list.push({
      key: 'whatsapp',
      label: 'Chat with us on WhatsApp',
      href: `https://wa.me/${digitsOf(details.whatsapp)}${
        message ? `?text=${encodeURIComponent(message)}` : ''
      }`,
    })
  }

  // Not set anywhere yet; here so that a link is all it takes to show one.
  if (details.facebook) {
    list.push({ key: 'facebook', label: 'Our Facebook page', href: details.facebook })
  }
  if (details.youtube) {
    list.push({ key: 'youtube', label: 'Our YouTube channel', href: details.youtube })
  }

  return list
}

/** The Contact Us column, in the order a customer would try them. */
export function contactLines(details) {
  const list = []

  if (details.phone) {
    list.push({
      key: 'phone',
      label: 'Call:',
      value: details.phone,
      href: `tel:+${digitsOf(details.phone)}`,
    })
  }

  if (details.whatsapp) {
    const message = details.whatsappMessage
    list.push({
      key: 'whatsapp',
      label: 'WhatsApp:',
      value: details.whatsapp,
      href: `https://wa.me/${digitsOf(details.whatsapp)}${
        message ? `?text=${encodeURIComponent(message)}` : ''
      }`,
      external: true,
    })
  }

  list.push({ key: 'hours', label: 'Customer support:', value: SUPPORT_HOURS })

  if (details.email) {
    list.push({
      key: 'email',
      label: 'Email:',
      value: details.email,
      href: `mailto:${details.email}`,
    })
  }

  return list
}
