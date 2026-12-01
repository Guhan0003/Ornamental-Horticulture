import { Suspense, lazy, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Glyph } from './ContactButton.jsx'
import DeliveryCheck from './DeliveryCheck.jsx'
import Gallery from './Gallery.jsx'
import Icon from './Icon.jsx'
import Leaf from './Leaf.jsx'
import { PlantAdd } from '../cart/CartButtons.jsx'
import SaveButton from '../cart/SaveButton.jsx'
import { inSize, useSizes } from '../cart/useSizes.js'
import PhotoLine from './PhotoLine.jsx'
import { imageSrc, prefetchPlant, recordTap, recordView } from '../lib/api.js'
import {
  availabilityLabel,
  buyAction,
  discountPercent,
  formatPrice,
  isSoldOut,
  realPhotoAction,
} from '../lib/commerce.js'
import { savedPincode } from '../lib/delivery.js'
import { LIGHT_SCALE } from '../lib/plantFormat.js'
import '../styles/plant.css'

const FALLBACK_BACKDROP = '#dfe2dc'

// Drawn only for a plant sold in two or more sizes (none yet), so it is a chunk
// of its own that most visits never fetch. See cart/SizePicker.jsx.
const SizePicker = lazy(() => import('../cart/SizePicker.jsx'))

/**
 * The plant page itself, rendered from one plant as the API returns it.
 * Optional sections simply don't render when empty, so a sparse plant still
 * reads as a finished page.
 */
export default function PlantView({ plant }) {
  const { profile, image } = plant
  const backdrop = image.background || FALLBACK_BACKDROP
  // The cover, then the rest in the order a visitor swipes through them.
  const photos = [image, ...(plant.gallery ?? [])]

  usePageChrome(plant.common_name, backdrop)

  // The page is on someone's screen, which is what a scan is. It is counted here,
  // by the page, and not by the request that fetched the data: that data is kept
  // at the CDN, and a request the CDN answers never reaches the server to count it.
  useEffect(() => {
    recordView(plant.slug)
  }, [plant.slug])

  const rootRef = useReveal(plant.slug)
  const buyRef = useRef(null)
  const pastBuy = useScrolledPast(buyRef)
  // The pincode the visitor last checked, so a returning one sees their date at once.
  const [pincode, setPincode] = useState(savedPincode)
  // The plant's sizes, read after the page is drawn. With only one (every plant
  // today) `size` stays null and the page is the plant's own.
  const sizes = useSizes(plant)
  const shown = inSize(plant, sizes.size)

  const { light, landscape_use: landscape, home_use: home } = profile
  const hasLight = light.label || light.ideal.length > 0
  const hasProfile =
    profile.environment || hasLight || landscape.items.length > 0 || home.items.length > 0

  return (
    <div className="pl" ref={rootRef} style={{ '--photo-bg': backdrop }}>
      <Gallery
        photos={photos}
        name={plant.common_name}
        realPhoto={realPhotoAction(plant, `${window.location.origin}/${plant.slug}`)}
      />

      <main className="pl-sheet">
        <header className="pl-identity">
          {profile.environment && (
            <span className="pl-chip pl-rise" style={{ '--i': 0 }}>
              <Icon name="home" className="pl-chip__icon" />
              {profile.environment} plant
            </span>
          )}
          <h1 className="pl-name pl-rise" style={{ '--i': 1 }}>
            {plant.common_name}
          </h1>
          {plant.scientific_name && (
            <p className="pl-latin pl-rise" style={{ '--i': 2 }}>
              {plant.scientific_name}
            </p>
          )}
          <BuyPanel
            plant={plant}
            shown={shown}
            sizes={sizes}
            panelRef={buyRef}
            pincode={pincode}
            onPincode={setPincode}
          />
        </header>

        {hasProfile && (
          <section className="pl-section" aria-labelledby="profile-title">
            <h2 id="profile-title" className="pl-label" data-reveal>
              Quick Profile
            </h2>

            <div className="pl-profile">
              {profile.environment && (
                <article className="pl-tile pl-tile--inline" data-reveal>
                  <TileHead icon="home" title="Environment" />
                  <p className="pl-tile__value">{profile.environment}</p>
                </article>
              )}

              {hasLight && (
                <article className="pl-tile" data-reveal>
                  <TileHead icon="sun" title="Light need" />
                  {light.label && <p className="pl-tile__value">{light.label}</p>}
                  {light.ideal.length > 0 && <LightMeter light={light} />}
                </article>
              )}

              {landscape.items.length > 0 && (
                <article className="pl-tile pl-tile--half" data-reveal>
                  <TileHead icon="landscape" title="Landscape use" />
                  <Chips items={landscape.items} />
                  {landscape.note && <p className="pl-tile__note">{landscape.note}</p>}
                </article>
              )}

              {home.items.length > 0 && (
                <article className="pl-tile pl-tile--half" data-reveal>
                  <TileHead icon="pot" title="Home use" />
                  <Chips items={home.items} />
                  {home.note && <p className="pl-tile__note">{home.note}</p>}
                </article>
              )}
            </div>
          </section>
        )}

        <section className="pl-section" aria-labelledby="snap-title">
          <h2 id="snap-title" className="pl-label" data-reveal>
            The Snap
          </h2>
          <blockquote className="pl-snap" data-reveal>
            <Leaf className="pl-snap__leaf" />
            <p>{plant.snap}</p>
          </blockquote>
        </section>

        <section className="pl-section" aria-labelledby="dive-title">
          <h2 id="dive-title" className="pl-label" data-reveal>
            The Deep Dive
          </h2>
          <ol className="pl-dive">
            {plant.deep_dive.map((item, index) => (
              <li className="pl-dive__item" key={`${index}-${item.title}`} data-reveal>
                <span className="pl-dive__marker">
                  <Icon name={item.icon} />
                </span>
                <div>
                  <h3 className="pl-dive__title">{item.title}</h3>
                  <p className="pl-dive__body">{item.body}</p>
                </div>
              </li>
            ))}
          </ol>
        </section>

        {plant.related?.length > 0 && <AlsoLike plants={plant.related} />}

        <footer className="pl-footer" data-reveal>
          <Leaf className="pl-footer__leaf" />
          <span>StomatalWorld</span>
          <span className="pl-footer__sub">Live plants, ready to take home</span>
          <PhotoLine
            className="pl-footer__photos"
            action={realPhotoAction(plant, `${window.location.origin}/${plant.slug}`)}
          />
        </footer>
      </main>

      <BuyBar plant={shown} shown={pastBuy} pincode={pincode} />
    </div>
  )
}

/** The link to the shop's WhatsApp, already naming the plant, its price and where it is going. */
function OrderLink({ plant, className, pincode }) {
  const action = buyAction(plant, `${window.location.origin}/${plant.slug}`, pincode)
  if (!action) return null

  return (
    <a
      className={className}
      href={action.href}
      target="_blank"
      rel="noreferrer"
      // Whatever the button says (order, check, ask the price), pressing it is a
      // customer reaching out about this plant, and the dashboard counts that.
      onClick={() => recordTap(plant.slug)}
    >
      <Glyph name="whatsapp" className="pl-cta__icon" />
      {action.label}
    </a>
  )
}

/**
 * What it costs and whether it can be had, directly under the name — the
 * second thing anyone in a shop wants to know after what the plant is.
 */
function BuyPanel({ plant, shown, sizes, panelRef, pincode, onPincode }) {
  // `shown` is the plant in the size chosen: its price, note and stock.
  const { price_minor: price, original_price_minor: original, currency } = shown
  const off = discountPercent(price, original)
  const sold = isSoldOut(shown)

  return (
    <section className="pl-buy pl-rise" style={{ '--i': 3 }} ref={panelRef} aria-label="Price">
      <div className="pl-buy__row">
        {price == null ? (
          <p className="pl-buy__ask">Price on request</p>
        ) : (
          <p className={`pl-buy__price${sold ? ' is-sold' : ''}`}>
            <span className="pl-buy__amount">{formatPrice(price, currency)}</span>
            {off > 0 && !sold && (
              <>
                <s className="pl-buy__was">{formatPrice(original, currency)}</s>
                <span className="pl-buy__off">{off}% off</span>
              </>
            )}
          </p>
        )}
        <span className={`pl-stock pl-stock--${shown.availability}`}>
          {availabilityLabel(shown.availability)}
        </span>
      </div>

      {shown.price_note && <p className="pl-buy__note">{shown.price_note}</p>}

      {sizes.sizes.length > 1 && (
        <Suspense fallback={null}>
          <SizePicker sizes={sizes.sizes} value={sizes.size} onChange={sizes.choose} />
        </Suspense>
      )}

      {/* A date for something that cannot be bought would only mislead. */}
      {!sold && <DeliveryCheck pincode={pincode} onCheck={onPincode} />}

      <OrderLink plant={shown} className="pl-cta" pincode={pincode} />
      {/* For someone who wants this and something else: collect them in the cart and
          send one message. The ♡ keeps it for later, sold out or not. */}
      <div className="pl-actions">
        <PlantAdd plant={plant} size={sizes.size} />
        <SaveButton plant={plant} />
      </div>
    </section>
  )
}

/**
 * The same button, kept in reach once the panel above has scrolled away. It
 * floats to the right of the contact button instead of covering it, so the
 * page never has two things competing for the bottom-left corner.
 */
function BuyBar({ plant, shown, pincode }) {
  if (!buyAction(plant)) return null
  const price = plant.price_minor

  return (
    <div className={`pl-buybar${shown ? ' is-shown' : ''}`} inert={!shown}>
      <span className="pl-buybar__price">
        {price == null ? 'Ask for price' : formatPrice(price, plant.currency)}
      </span>
      <OrderLink plant={plant} className="pl-cta pl-cta--bar" pincode={pincode} />
    </div>
  )
}

/** True once an element has scrolled off the top of the screen — not while it is still below. */
function useScrolledPast(ref) {
  const [past, setPast] = useState(false)

  useEffect(() => {
    const element = ref.current
    if (!element || !('IntersectionObserver' in window)) return

    const observer = new IntersectionObserver(([entry]) => {
      setPast(!entry.isIntersecting && entry.boundingClientRect.top < 0)
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [ref])

  return past
}

/**
 * Pass the travelling name from the hero to the card being tapped.
 *
 * Only one element on a page may carry a view-transition name, so the hero
 * gives it up as the card takes it: the browser then matches that card to the
 * next page's hero and moves the photo between them, instead of the page
 * flashing white and fetching it again.
 */
export function handOver(event) {
  if (!document.startViewTransition) return

  const hero = document.querySelector('.pl-hero__img')
  if (hero) hero.style.viewTransitionName = 'none'

  const photo = event.currentTarget.querySelector('img')
  if (photo) photo.style.viewTransitionName = 'plant-photo'
}

/**
 * Three plants like this one.
 *
 * A QR scan lands here and used to end here. These are shown as photos
 * because that is how anyone recognises a plant — the name underneath is
 * confirmation, not the hook.
 */
function AlsoLike({ plants }) {
  const ref = useRef(null)

  // Fetch them once the shelf is actually on screen, so tapping one opens it
  // immediately. Nobody hovers on a phone, so there is no earlier signal.
  useEffect(() => {
    const shelf = ref.current
    if (!shelf) return

    const warm = () => plants.forEach((plant) => prefetchPlant(plant.slug))

    if (!('IntersectionObserver' in window)) return warm()

    const observer = new IntersectionObserver(
      (entries) => {
        if (!entries.some((entry) => entry.isIntersecting)) return
        warm()
        observer.disconnect()
      },
      { rootMargin: '200px' },
    )
    observer.observe(shelf)
    return () => observer.disconnect()
  }, [plants])

  return (
    <section className="pl-section" aria-labelledby="also-title" ref={ref}>
      <h2 id="also-title" className="pl-label" data-reveal>
        You may also like
      </h2>

      <ul className="pl-also" data-reveal>
        {plants.map((plant) => (
          <li key={plant.slug}>
            <Link className="pl-also__card" to={`/${plant.slug}`} viewTransition onClick={handOver}>
              <span
                className="pl-also__frame"
                style={{
                  backgroundColor: plant.image.background || undefined,
                  backgroundImage: plant.image.placeholder
                    ? `url("${plant.image.placeholder}")`
                    : undefined,
                }}
              >
                <img src={imageSrc(plant.image.url)} alt="" loading="lazy" decoding="async" />
              </span>
              <span className="pl-also__name">{plant.common_name}</span>
              {plant.price_minor != null && !isSoldOut(plant) && (
                <span className="pl-also__price">{formatPrice(plant.price_minor, plant.currency)}</span>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}

function TileHead({ icon, title }) {
  return (
    <h3 className="pl-tile__head">
      <span className="pl-tile__icon">
        <Icon name={icon} />
      </span>
      {title}
    </h3>
  )
}

function Chips({ items }) {
  return (
    <ul className="pl-chips">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  )
}

function LightMeter({ light }) {
  const levelOf = (index) =>
    light.ideal.includes(index) ? 'ideal' : light.tolerates.includes(index) ? 'ok' : 'no'

  return (
    <div className="pl-meter">
      <div className="pl-meter__bar" aria-hidden="true">
        {LIGHT_SCALE.map((step, index) => (
          <span
            key={step}
            className={`pl-meter__seg pl-meter__seg--${levelOf(index)}`}
            style={{ '--i': index }}
          />
        ))}
      </div>
      <div className="pl-meter__labels" aria-hidden="true">
        {LIGHT_SCALE.map((step) => (
          <span key={step}>{step}</span>
        ))}
      </div>
      <p className="pl-meter__legend">
        <span className="pl-dot pl-dot--ideal" /> Ideal
        {light.tolerates.length > 0 && (
          <>
            <span className="pl-dot pl-dot--ok" /> {light.note || 'Tolerated'}
          </>
        )}
      </p>
    </div>
  )
}

/** Title, light page background and browser chrome colour while a plant is open. */
function usePageChrome(name, backdrop) {
  useEffect(() => {
    const previousTitle = document.title
    const meta = document.querySelector('meta[name="theme-color"]')
    const previousColor = meta?.getAttribute('content')

    document.title = `${name} — StomatalWorld`
    meta?.setAttribute('content', backdrop)
    document.body.classList.add('is-plant')

    return () => {
      document.title = previousTitle
      if (previousColor) meta?.setAttribute('content', previousColor)
      document.body.classList.remove('is-plant')
    }
  }, [name, backdrop])
}

/** Fades sections in as they scroll into view. */
function useReveal(key) {
  const rootRef = useRef(null)

  useEffect(() => {
    const root = rootRef.current
    if (!root) return

    const targets = root.querySelectorAll('[data-reveal]')
    if (!('IntersectionObserver' in window)) {
      targets.forEach((el) => el.classList.add('is-visible'))
      return
    }

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return
          entry.target.classList.add('is-visible')
          observer.unobserve(entry.target)
        })
      },
      { rootMargin: '0px 0px -8% 0px', threshold: 0.15 },
    )

    targets.forEach((el) => observer.observe(el))
    return () => observer.disconnect()
  }, [key])

  return rootRef
}
