'use strict'

/**
 * What a link to a plant looks like when it is pasted into WhatsApp, or found by
 * Google.
 *
 * The site is a single page that fills itself in with JavaScript, and neither
 * WhatsApp nor most crawlers run JavaScript. Left alone, every plant's link
 * shows the same title and no photo. These functions take the page the browser
 * would get and write the plant's own name, price, description and photo into
 * its <head>, so the link says what it is.
 *
 * Nothing here touches the network or the page. That keeps it easy to test, and
 * leaves the two functions in /api (which do fetch) as thin as possible.
 */

const SITE_NAME = 'StomatalWorld'
// The shop's own domain. `www` is the canonical host: the apex redirects to it, and
// the older stomatalworld.vercel.app address still answers, so a link that was
// shared or a label that was printed before the domain moved keeps working. Every
// address this file writes — canonical, og:url, the sitemap — must name one host,
// or Google and WhatsApp treat the same page on two hosts as two pages. SITE_URL
// overrides it without a code change if the domain ever moves again.
const DEFAULT_SITE_URL = 'https://www.stomatalworld.app'
const DEFAULT_API_URL = 'https://api.stomatalworld.app'

const escapeHtml = (value) =>
  String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')

/** 44900 → "₹449", 7550 → "₹75.50". The same rule the shop pages use. */
function formatPrice(minor, currency = 'INR') {
  if (minor == null) return ''
  const digits = minor % 100 === 0 ? 0 : 2
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency,
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(minor / 100)
}

/** One line of at most `max` characters, cut at a word, with an ellipsis. */
function clip(text, max) {
  const flat = String(text ?? '').replace(/\s+/g, ' ').trim()
  if (flat.length <= max) return flat

  const cut = flat.slice(0, max - 1)
  const space = cut.lastIndexOf(' ')
  const trimmed = space > max * 0.6 ? cut.slice(0, space) : cut
  return `${trimmed.replace(/[\s,;:.\-–—]+$/, '')}…`
}

/**
 * The address of one of the shop's own pages — a plant or a policy — always with
 * the closing slash: https://www.stomatalworld.app/peace-lily/
 *
 * The build writes each of those pages as a folder (peace-lily/index.html), and
 * Amplify answers the address without the slash with a 301 to the one with it.
 * Google will not index an address that redirects, so the canonical tag, og:url,
 * the sitemap and every link written here must name the slash form, the one that
 * answers 200. The app's own links use the same form (frontend/src/lib/paths.js).
 */
const pageUrl = (siteUrl, slug) => `${siteUrl}/${slug}/`

/** The API hands back full links in production, and paths when run locally. */
const absoluteUrl = (url, apiUrl) => (/^https?:\/\//.test(url || '') ? url : `${apiUrl}${url || ''}`)

/** Everything a link preview or a search result needs to know about a plant. */
function plantMeta(plant, { siteUrl = DEFAULT_SITE_URL, apiUrl = DEFAULT_API_URL } = {}) {
  const soldOut = plant.availability === 'sold_out'
  const price = formatPrice(plant.price_minor, plant.currency)

  let ogTitle = plant.common_name
  if (soldOut) ogTitle += ' — Sold out'
  else if (price && plant.availability !== 'ask') ogTitle += ` — ${price}`

  return {
    slug: plant.slug,
    // Same shape the page itself sets once it has loaded.
    title: `${plant.common_name} — ${SITE_NAME}`,
    ogTitle,
    description: clip(plant.snap, 180),
    url: pageUrl(siteUrl, plant.slug),
    image: absoluteUrl(plant.image && plant.image.url, apiUrl),
    imageAlt: (plant.image && plant.image.alt) || plant.common_name,
    priceMinor: plant.price_minor,
    currency: plant.currency || 'INR',
    availability: plant.availability,
    scientificName: plant.scientific_name || '',
  }
}

/**
 * What every offer says about delivery and returns, for Google's merchant listings.
 *
 * Delivery: free, anywhere in India. Dispatched within 2 working days of an order
 * being confirmed, then 1 to 5 working days on the road — the shortest near window
 * and the longest far one in frontend/src/lib/delivery.js, which the Shipping Policy
 * page and the pincode check use. share.test.js checks the two agree.
 *
 * Returns: a healthy plant cannot be sent back, so Google is told "no returns". A
 * plant that arrives damaged is replaced, which the Return Policy page explains;
 * that is a replacement, not a return a shopper can choose.
 */
const SHIPPING = Object.freeze({ country: 'IN', handling: [0, 2], transit: [1, 5] })

const days = ([minValue, maxValue]) => ({
  '@type': 'QuantitativeValue',
  minValue,
  maxValue,
  unitCode: 'DAY',
})

function shippingDetails(currency) {
  return {
    '@type': 'OfferShippingDetails',
    shippingRate: { '@type': 'MonetaryAmount', value: 0, currency },
    shippingDestination: { '@type': 'DefinedRegion', addressCountry: SHIPPING.country },
    deliveryTime: {
      '@type': 'ShippingDeliveryTime',
      handlingTime: days(SHIPPING.handling),
      transitTime: days(SHIPPING.transit),
    },
  }
}

const RETURN_POLICY = Object.freeze({
  '@type': 'MerchantReturnPolicy',
  applicableCountry: 'IN',
  returnPolicyCategory: 'https://schema.org/MerchantReturnNotPermitted',
})

/** A schema.org Product, so a search result can show the price and stock. */
function productJsonLd(meta, snap) {
  const product = {
    '@context': 'https://schema.org',
    '@type': 'Product',
    name: meta.ogTitle.split(' — ')[0],
    sku: meta.slug,
    url: meta.url,
    description: clip(snap, 300),
    // Live plants carry no barcode (GTIN). The shop grows and sells them under its
    // own name, so the brand is the identifier Google gets.
    brand: { '@type': 'Brand', name: SITE_NAME },
  }
  if (meta.image) product.image = [meta.image]

  // "Ask us" means there is no firm price to promise, so say nothing about one.
  if (meta.priceMinor != null && meta.availability !== 'ask') {
    product.offers = {
      '@type': 'Offer',
      url: meta.url,
      price: (meta.priceMinor / 100).toFixed(2),
      priceCurrency: meta.currency,
      availability:
        meta.availability === 'sold_out'
          ? 'https://schema.org/OutOfStock'
          : 'https://schema.org/InStock',
      shippingDetails: shippingDetails(meta.currency),
      hasMerchantReturnPolicy: { ...RETURN_POLICY },
    }
  }
  return product
}

/** JSON that is safe to put inside a <script> element. */
const jsonForScript = (value) => JSON.stringify(value).replace(/</g, '\\u003c')

// The tags a plant's own page replaces, wherever the base page put them. The last
// one is the base page's Organization block: the home page says who the shop is,
// and a plant's page says what the plant is, so only one of the two is ever on a
// page. It is taken out here and the Product block is added below.
const REPLACED_TAGS = [
  /<title>[\s\S]*?<\/title>/i,
  /<meta\s+name="description"[\s\S]*?\/>/gi,
  /<meta\s+property="og:[^"]*"[\s\S]*?\/>/gi,
  /<meta\s+name="twitter:[^"]*"[\s\S]*?\/>/gi,
  /<link\s+rel="canonical"[^>]*>/gi,
  /<script\s+type="application\/ld\+json"[\s\S]*?<\/script>/gi,
]

/**
 * Put a plant's tags into the page's <head>.
 *
 * The tags the base page already has are taken out first, so a crawler finds
 * exactly one title, one description and one image, and they are the plant's.
 */
function injectMeta(html, meta, snap) {
  let page = html
  for (const tag of REPLACED_TAGS) page = page.replace(tag, '')

  const e = escapeHtml
  const tags = [
    `<title>${e(meta.title)}</title>`,
    `<meta name="description" content="${e(meta.description)}" />`,
    `<link rel="canonical" href="${e(meta.url)}" />`,
    `<meta property="og:type" content="product" />`,
    `<meta property="og:site_name" content="${SITE_NAME}" />`,
    `<meta property="og:title" content="${e(meta.ogTitle)}" />`,
    `<meta property="og:description" content="${e(meta.description)}" />`,
    `<meta property="og:url" content="${e(meta.url)}" />`,
    meta.image ? `<meta property="og:image" content="${e(meta.image)}" />` : '',
    meta.image ? `<meta property="og:image:alt" content="${e(meta.imageAlt)}" />` : '',
    meta.priceMinor != null && meta.availability !== 'ask'
      ? `<meta property="product:price:amount" content="${(meta.priceMinor / 100).toFixed(2)}" />\n    <meta property="product:price:currency" content="${e(meta.currency)}" />`
      : '',
    `<meta name="twitter:card" content="summary_large_image" />`,
    `<script type="application/ld+json">${jsonForScript(productJsonLd(meta, snap))}</script>`,
  ].filter(Boolean)

  return page.replace('</head>', `    ${tags.join('\n    ')}\n  </head>`)
}

/* ---------------- the words of the page, for a crawler that runs no JavaScript ---------------- */

/**
 * The site draws itself with JavaScript. Left empty, the div it draws into is
 * a blank page to a crawler that does not run scripts, and Google has to come
 * back a second time, later, to render it before it can read a word. On a new
 * domain that delay is the difference between being found this month and next.
 *
 * So these words are written into that div: the same names, prices and
 * descriptions the app draws. It has to stay that way. Showing a crawler
 * something a visitor cannot see is cloaking, and is punished.
 *
 * The build serves that file to people as well as to crawlers. The words are
 * plain HTML, so they would flash on screen until the script replaces them.
 * The shell marks the div as booting and hides it; the script takes that mark
 * off once it has drawn. Keep the mark when it is there. A browser with no
 * JavaScript is told to show the words, which is the same page, not a second one.
 *
 * The list is also how Google finds the plants. Every plant page is linked from
 * the home page, so a crawler can walk the whole shop from the front door
 * instead of relying on the sitemap alone.
 */
function injectBody(html, bodyHtml) {
  return html.replace(
    /<div id="root"( class="booting")?><\/div>/,
    `<div id="root"$1>${bodyHtml}</div>`,
  )
}

/** One plant's line in the shop's list: its name, what it costs, and a way in. */
function plantListItem(plant, siteUrl) {
  const e = escapeHtml
  const price = formatPrice(plant.price_minor, plant.currency)
  const sold = plant.availability === 'sold_out'

  const detail = sold ? 'Sold out' : price || 'Price on request'
  const note = plant.price_note ? ` (${e(plant.price_note)})` : ''
  const latin = plant.scientific_name ? ` <i>${e(plant.scientific_name)}</i>` : ''

  return (
    `<li><a href="${e(pageUrl(siteUrl, plant.slug))}">${e(plant.common_name)}</a>` +
    `${latin} — ${e(detail)}${note}</li>`
  )
}

/**
 * The home page as words: the shop, then every plant with its price and a link.
 *
 * This is the page that answers a search for the shop's name, and until now the
 * only thing on it a crawler could read was the title.
 */
function shopBodyHtml(plants, siteUrl = DEFAULT_SITE_URL) {
  const e = escapeHtml
  const items = plants.map((plant) => plantListItem(plant, siteUrl)).join('\n      ')

  return `
      <h1>${SITE_NAME} — Live plants, ready to take home</h1>
      <p>${SITE_NAME} sells live indoor and outdoor plants. Every plant has its own
      page, with what it costs, the light it wants and how to look after it. Orders
      go to the shop on WhatsApp.</p>
      <h2>Our plants</h2>
      <ul>
      ${items}
      </ul>
      <p><a href="${e(siteUrl)}/">${e(siteUrl.replace(/^https?:\/\//, ''))}</a></p>
    `
}

/**
 * One plant page as words: what it is, what it costs, and everything its page
 * says about it, in the order the page says it.
 *
 * The suggestions at the end are links on purpose. They are how a crawler that
 * arrives on one plant — which, with QR codes, is how almost everyone arrives —
 * finds its way to the others.
 */
function plantBodyHtml(plant, siteUrl = DEFAULT_SITE_URL) {
  const e = escapeHtml
  const profile = plant.profile || {}
  const light = profile.light || {}
  const price = formatPrice(plant.price_minor, plant.currency)
  const parts = [`<h1>${e(plant.common_name)}</h1>`]

  if (plant.scientific_name) parts.push(`<p><i>${e(plant.scientific_name)}</i></p>`)

  const availability =
    plant.availability === 'sold_out'
      ? 'Sold out'
      : plant.availability === 'ask'
        ? 'Ask us'
        : 'In stock'
  const amount = price || 'Price on request'
  parts.push(
    `<p>${e(amount)}${plant.price_note ? ` — ${e(plant.price_note)}` : ''} · ${e(availability)}</p>`,
  )

  parts.push(`<p>${e(plant.snap)}</p>`)

  if (profile.environment) parts.push(`<p>Environment: ${e(profile.environment)}</p>`)
  if (light.label) {
    parts.push(`<p>Light: ${e(light.label)}${light.note ? ` (${e(light.note)})` : ''}</p>`)
  }

  for (const point of plant.deep_dive || []) {
    parts.push(`<h2>${e(point.title)}</h2>`, `<p>${e(point.body)}</p>`)
  }

  const related = plant.related || []
  if (related.length) {
    const links = related
      .map((other) => `<li><a href="${e(pageUrl(siteUrl, other.slug))}">${e(other.common_name)}</a></li>`)
      .join('\n      ')
    parts.push('<h2>You may also like</h2>', `<ul>\n      ${links}\n      </ul>`)
  }

  parts.push(`<p><a href="${e(siteUrl)}/">All plants at ${SITE_NAME}</a></p>`)

  return `\n      ${parts.join('\n      ')}\n    `
}

/* ---------------- an order, for the link in a customer's WhatsApp message ---------------- */

const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/
// Keep in step with MAX_ITEMS and MAX_QTY in frontend/src/lib/list.js.
const MAX_ORDER_PLANTS = 15
const MAX_ORDER_QTY = 9

/**
 * The plants an order link names, in order: [{ slug, qty }]. The same reading as the
 * page's own (frontend/src/lib/list.js), because a link preview must describe the
 * same order the page will show. Nothing in a link is trusted: anything that is not
 * a plant's address is skipped, a plant named twice counts once, and a quantity is
 * kept between 1 and 9.
 */
function parseOrder(text) {
  const seen = new Set()
  const order = []

  for (const part of String(text == null ? '' : text).split(',')) {
    const [slug, qty = '1', extra] = part.trim().toLowerCase().split('.')
    if (extra !== undefined || !SLUG.test(slug) || slug.length > 160 || seen.has(slug)) continue

    seen.add(slug)
    const n = Math.trunc(Number(qty))
    order.push({ slug, qty: Number.isFinite(n) ? Math.min(MAX_ORDER_QTY, Math.max(1, n)) : 1 })
    if (order.length === MAX_ORDER_PLANTS) break
  }
  return order
}

/**
 * What a link to an order shows in WhatsApp: how many plants and what they come to,
 * the names of the first few, and the first plant's photo.
 *
 * `plants` is the shop's list. A plant that is sold out or no longer there is left
 * out, as it is on the page and in the message itself.
 */
function orderMeta(wanted, plants, { siteUrl = DEFAULT_SITE_URL, apiUrl = DEFAULT_API_URL } = {}) {
  const bySlug = new Map(plants.map((plant) => [plant.slug, plant]))
  const rows = wanted
    .filter(({ slug }) => bySlug.has(slug))
    .map(({ slug, qty }) => ({ plant: bySlug.get(slug), qty }))
    .filter(({ plant }) => plant.availability !== 'sold_out')

  const pieces = rows.reduce((sum, { qty }) => sum + qty, 0)
  const priced = rows.filter(({ plant }) => plant.price_minor != null)
  const total = priced.reduce((sum, { plant, qty }) => sum + plant.price_minor * qty, 0)
  const currency = (priced[0] && priced[0].plant.currency) || 'INR'

  const count = `${rows.length} ${rows.length === 1 ? 'plant' : 'plants'}`
  let ogTitle = rows.length ? `Plant order — ${count}` : 'Plant order'
  if (priced.length) {
    ogTitle += ` · ${formatPrice(total, currency)}`
    if (priced.length < rows.length) ogTitle += ' + more'
  }

  const names = rows.map(({ plant, qty }) => (qty > 1 ? `${plant.common_name} × ${qty}` : plant.common_name))
  const shown = names.slice(0, 4).join(', ') + (names.length > 4 ? ` and ${names.length - 4} more` : '')
  const description = rows.length
    ? clip(`${shown}. Tap to see every plant with its photo.`, 180)
    : 'A plant order from StomatalWorld.'

  const first = rows[0] && rows[0].plant
  const parts = wanted.map(({ slug, qty }) => (qty > 1 ? `${slug}.${qty}` : slug)).join(',')

  return {
    title: `Plant order — ${SITE_NAME}`,
    ogTitle,
    description,
    url: `${siteUrl}/order${parts ? `?p=${parts}` : ''}`,
    image: first ? absoluteUrl(first.image && first.image.url, apiUrl) : '',
    imageAlt: first ? (first.image && first.image.alt) || first.common_name : '',
    pieces,
  }
}

/**
 * Put an order's tags into the page's <head>, in place of the generic ones.
 *
 * Marked noindex: one person's order is not something for a search engine to list,
 * and the address is not in the sitemap either.
 */
function injectOrderMeta(html, meta) {
  let page = html
  for (const tag of REPLACED_TAGS) page = page.replace(tag, '')

  const e = escapeHtml
  const tags = [
    `<title>${e(meta.title)}</title>`,
    `<meta name="description" content="${e(meta.description)}" />`,
    `<meta name="robots" content="noindex" />`,
    `<link rel="canonical" href="${e(meta.url)}" />`,
    `<meta property="og:type" content="website" />`,
    `<meta property="og:site_name" content="${SITE_NAME}" />`,
    `<meta property="og:title" content="${e(meta.ogTitle)}" />`,
    `<meta property="og:description" content="${e(meta.description)}" />`,
    `<meta property="og:url" content="${e(meta.url)}" />`,
    meta.image ? `<meta property="og:image" content="${e(meta.image)}" />` : '',
    meta.image ? `<meta property="og:image:alt" content="${e(meta.imageAlt)}" />` : '',
    `<meta name="twitter:card" content="summary_large_image" />`,
  ].filter(Boolean)

  return page.replace('</head>', `    ${tags.join('\n    ')}\n  </head>`)
}

/* ---------------- the shop's own pages ---------------- */

/**
 * The addresses of the pages the footer links to, in the order it lists them.
 *
 * Their words are in frontend/src/data/pages.js and are baked into the build as
 * catalogue/pages.json, so nothing here knows what any of them say — only which
 * addresses exist, which is what the sitemap and the handler's check need.
 *
 * Keep in step with the routes in frontend/src/App.jsx and with RESERVED_SLUGS
 * in backend/app/schemas/common.py, which stops a plant taking one of them.
 */
const INFO_PAGE_SLUGS = ['about', 'support', 'privacy', 'returns', 'shipping', 'terms']

/** Everything a search result or a link preview needs to know about one of them. */
function pageMeta(page, slug, { siteUrl = DEFAULT_SITE_URL } = {}) {
  return {
    slug,
    title: `${page.title} — ${SITE_NAME}`,
    ogTitle: page.title,
    description: clip(page.lede, 180),
    url: pageUrl(siteUrl, slug),
  }
}

/**
 * Put one of those pages' tags into the <head>, in place of the generic ones.
 *
 * No image and no product tags: a policy has neither. Unlike an order, these are
 * meant to be indexed, so nothing here says noindex and they are in the sitemap.
 */
function injectPageMeta(html, meta) {
  let page = html
  for (const tag of REPLACED_TAGS) page = page.replace(tag, '')

  const e = escapeHtml
  const tags = [
    `<title>${e(meta.title)}</title>`,
    `<meta name="description" content="${e(meta.description)}" />`,
    `<link rel="canonical" href="${e(meta.url)}" />`,
    `<meta property="og:type" content="article" />`,
    `<meta property="og:site_name" content="${SITE_NAME}" />`,
    `<meta property="og:title" content="${e(meta.ogTitle)}" />`,
    `<meta property="og:description" content="${e(meta.description)}" />`,
    `<meta property="og:url" content="${e(meta.url)}" />`,
    `<meta name="twitter:card" content="summary" />`,
  ]

  return page.replace('</head>', `    ${tags.join('\n    ')}\n  </head>`)
}

/**
 * One of those pages as words, in the order the page itself draws them.
 *
 * The same reading as frontend/src/pages/InfoPage.jsx: the title, the line under
 * it, then each section's heading, its list and its paragraphs. A section that
 * has both puts the list first, because that is where the page puts it. Keeping
 * the two in the same order is what keeps this a copy of the page rather than a
 * second, different page written for a crawler.
 */
function pageBodyHtml(page, siteUrl = DEFAULT_SITE_URL) {
  const e = escapeHtml
  const parts = [`<h1>${e(page.title)}</h1>`, `<p>${e(page.lede)}</p>`]

  for (const section of page.sections || []) {
    if (section.heading) parts.push(`<h2>${e(section.heading)}</h2>`)

    if (Array.isArray(section.list) && section.list.length > 0) {
      const items = section.list.map((item) => `<li>${e(item)}</li>`).join('\n        ')
      parts.push(`<ul>\n        ${items}\n      </ul>`)
    }

    for (const paragraph of section.paragraphs || []) parts.push(`<p>${e(paragraph)}</p>`)
  }

  // The way back to the shop, so a crawler that arrives on a policy can walk on.
  parts.push(`<p><a href="${e(siteUrl)}/">${SITE_NAME}</a></p>`)

  return `\n      ${parts.join('\n      ')}\n    `
}

/**
 * The address a request arrived on, used only to fetch the page it would have got.
 * Falls back to the site's own address if the headers look wrong, so a made-up
 * host header can never make this function fetch somewhere else.
 */
function requestOrigin(headers, fallback = DEFAULT_SITE_URL) {
  const host = String(headers['x-forwarded-host'] || headers.host || '')
    .split(',')[0]
    .trim()
  const proto = String(headers['x-forwarded-proto'] || 'https')
    .split(',')[0]
    .trim()

  return /^[a-z0-9.-]+(:\d+)?$/i.test(host) && /^https?$/.test(proto) ? `${proto}://${host}` : fallback
}

/**
 * sitemap.xml: the home page, every plant, and the shop's own pages.
 *
 * Only a plant carries a lastmod, because only a plant has a day it was last
 * saved. A policy changes when the code changes, and a date invented here would
 * be a worse answer than none.
 */
function sitemapXml(plants, siteUrl = DEFAULT_SITE_URL) {
  const entry = (loc, lastmod) =>
    `  <url><loc>${escapeHtml(loc)}</loc>${lastmod ? `<lastmod>${lastmod}</lastmod>` : ''}</url>`

  const newest = plants.map((p) => (p.updated_at || '').slice(0, 10)).sort().pop()
  const urls = [
    entry(`${siteUrl}/`, newest),
    ...plants.map((p) => entry(pageUrl(siteUrl, p.slug), (p.updated_at || '').slice(0, 10))),
    ...INFO_PAGE_SLUGS.map((slug) => entry(pageUrl(siteUrl, slug))),
  ]

  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls.join('\n')}\n</urlset>\n`
}

module.exports = {
  DEFAULT_API_URL,
  DEFAULT_SITE_URL,
  INFO_PAGE_SLUGS,
  // Exported so the parity test can check they are the same numbers the shop
  // uses (frontend/src/lib/orderLink.test.js).
  MAX_ORDER_PLANTS,
  MAX_ORDER_QTY,
  SHIPPING,
  SITE_NAME,
  absoluteUrl,
  clip,
  escapeHtml,
  formatPrice,
  injectBody,
  injectMeta,
  injectOrderMeta,
  injectPageMeta,
  orderMeta,
  pageBodyHtml,
  pageUrl,
  pageMeta,
  parseOrder,
  plantBodyHtml,
  plantMeta,
  productJsonLd,
  requestOrigin,
  shopBodyHtml,
  sitemapXml,
}
