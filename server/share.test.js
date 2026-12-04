'use strict'

const test = require('node:test')
const assert = require('node:assert/strict')

const {
  INFO_PAGE_SLUGS,
  clip,
  escapeHtml,
  formatPrice,
  injectMeta,
  injectOrderMeta,
  orderMeta,
  parseOrder,
  plantMeta,
  productJsonLd,
  requestOrigin,
  sitemapXml,
  SHIPPING,
} = require('./share.js')

const SITE = 'https://shop.example'
const API = 'https://api.example'

const BASE = `<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <title>StomatalWorld — Live plants, ready to take home</title>
    <meta
      name="description"
      content="The generic site description."
    />
    <meta property="og:title" content="Generic title" />
    <meta property="og:image" content="https://shop.example/og-image.png" />
    <meta name="twitter:card" content="summary" />
    <link rel="canonical" href="https://shop.example/" />
    <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": "StomatalWorld"
      }
    </script>
  </head>
  <body><div id="root"></div></body>
</html>`

const birkin = {
  slug: 'philodendron-birkin',
  common_name: 'Philodendron Birkin',
  scientific_name: "Philodendron 'Birkin'",
  snap: 'A compact, self-heading Philodendron whose dark leaves carry fine creamy pinstripes.',
  price_minor: 44900,
  currency: 'INR',
  availability: 'in_stock',
  image: { url: 'https://img.example/birkin.webp', alt: 'Birkin leaves' },
  updated_at: '2026-11-10T13:36:54.455454Z',
}

const meta = (plant = birkin) => plantMeta(plant, { siteUrl: SITE, apiUrl: API })

test('prices read the way the shop pages show them', () => {
  assert.equal(formatPrice(44900), '₹449')
  assert.equal(formatPrice(7550), '₹75.50')
  assert.equal(formatPrice(null), '')
})

test('clip cuts at a word and adds an ellipsis only when it had to cut', () => {
  assert.equal(clip('short text', 50), 'short text')
  const cut = clip('one two three four five six seven', 20)
  assert.ok(cut.length <= 20)
  assert.ok(cut.endsWith('…'))
  assert.ok(!cut.includes('  '))
})

test('escapeHtml neutralises anything that could break out of an attribute', () => {
  assert.equal(escapeHtml(`"><script>x</script>`), '&quot;&gt;&lt;script&gt;x&lt;/script&gt;')
})

test('the preview title carries the price, or says sold out, or says nothing about price', () => {
  assert.equal(meta().ogTitle, 'Philodendron Birkin — ₹449')
  assert.equal(meta({ ...birkin, availability: 'sold_out' }).ogTitle, 'Philodendron Birkin — Sold out')
  assert.equal(meta({ ...birkin, availability: 'ask' }).ogTitle, 'Philodendron Birkin')
  assert.equal(meta({ ...birkin, price_minor: null }).ogTitle, 'Philodendron Birkin')
})

test('the page title matches the one the page sets itself once loaded', () => {
  assert.equal(meta().title, 'Philodendron Birkin — StomatalWorld')
})

test('a photo path from the local API is made into a full link', () => {
  const local = meta({ ...birkin, image: { url: '/media/birkin.webp', alt: '' } })
  assert.equal(local.image, 'https://api.example/media/birkin.webp')
  assert.equal(local.imageAlt, 'Philodendron Birkin')
})

test('injecting leaves exactly one title, description, canonical and image', () => {
  const page = injectMeta(BASE, meta(), birkin.snap)

  assert.equal((page.match(/<title>/g) || []).length, 1)
  assert.match(page, /<title>Philodendron Birkin — StomatalWorld<\/title>/)
  assert.equal((page.match(/name="description"/g) || []).length, 1)
  assert.equal((page.match(/rel="canonical"/g) || []).length, 1)
  assert.equal((page.match(/property="og:image"/g) || []).length, 1)
  assert.equal((page.match(/name="twitter:card"/g) || []).length, 1)

  // The base page says who the shop is; a plant's page says what the plant is.
  // Two blocks would describe one page as both, so the first is taken out.
  assert.equal((page.match(/application\/ld\+json/g) || []).length, 1)
  assert.ok(!page.includes('"@type": "Organization"'))

  assert.ok(!page.includes('The generic site description'))
  assert.ok(!page.includes('Generic title'))
  assert.ok(!page.includes('og-image.png'))

  assert.match(page, /og:title" content="Philodendron Birkin — ₹449"/)
  assert.match(page, /og:image" content="https:\/\/img\.example\/birkin\.webp"/)
  assert.match(page, /href="https:\/\/shop\.example\/philodendron-birkin\/"/)
  assert.match(page, /product:price:amount" content="449\.00"/)

  // The rest of the page is untouched, so the app still loads from it.
  assert.match(page, /<div id="root"><\/div>/)
  assert.match(page, /<meta charset="UTF-8" \/>/)
})

test('a plant name with quotes or tags cannot break the page', () => {
  const nasty = { ...birkin, common_name: `Evil "><script>alert(1)</script>`, snap: `x "quoted" <b>` }
  const page = injectMeta(BASE, meta(nasty), nasty.snap)

  assert.ok(!page.includes('<script>alert(1)</script>'))
  assert.ok(!/content="Evil "/.test(page))
})

test('the structured data is valid JSON and cannot close its own script tag', () => {
  const tricky = { ...birkin, snap: 'a </script><script>alert(1)</script> b' }
  const page = injectMeta(BASE, meta(tricky), tricky.snap)

  const block = page.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/)
  assert.ok(block, 'the data block is there and ends where it should')
  const parsed = JSON.parse(block[1])
  assert.equal(parsed['@type'], 'Product')
  assert.equal(parsed.description.includes('alert(1)'), true)
  assert.ok(!block[1].includes('</script>'))
})

test('the structured data carries price and stock, and drops them when there is no firm price', () => {
  const inStock = productJsonLd(meta(), birkin.snap)
  assert.equal(inStock.offers.price, '449.00')
  assert.equal(inStock.offers.priceCurrency, 'INR')
  assert.equal(inStock.offers.availability, 'https://schema.org/InStock')

  const soldOut = productJsonLd(meta({ ...birkin, availability: 'sold_out' }), birkin.snap)
  assert.equal(soldOut.offers.availability, 'https://schema.org/OutOfStock')

  assert.equal(productJsonLd(meta({ ...birkin, availability: 'ask' }), birkin.snap).offers, undefined)
  assert.equal(productJsonLd(meta({ ...birkin, price_minor: null }), birkin.snap).offers, undefined)
})

// Search Console, December 2026: "No global identifier provided", "Missing field
// shippingDetails" and "Missing field hasMerchantReturnPolicy" on every plant.
test('a plant names its brand, free delivery across India, and no returns', () => {
  const product = productJsonLd(meta(), birkin.snap)
  assert.deepEqual(product.brand, { '@type': 'Brand', name: 'StomatalWorld' })

  const { shippingDetails, hasMerchantReturnPolicy } = product.offers
  assert.equal(shippingDetails['@type'], 'OfferShippingDetails')
  assert.deepEqual(shippingDetails.shippingRate, { '@type': 'MonetaryAmount', value: 0, currency: 'INR' })
  assert.deepEqual(shippingDetails.shippingDestination, { '@type': 'DefinedRegion', addressCountry: 'IN' })
  const { handlingTime, transitTime } = shippingDetails.deliveryTime
  assert.deepEqual([handlingTime.minValue, handlingTime.maxValue, handlingTime.unitCode], [0, 2, 'DAY'])
  assert.deepEqual([transitTime.minValue, transitTime.maxValue, transitTime.unitCode], [1, 5, 'DAY'])

  assert.deepEqual(hasMerchantReturnPolicy, {
    '@type': 'MerchantReturnPolicy',
    applicableCountry: 'IN',
    returnPolicyCategory: 'https://schema.org/MerchantReturnNotPermitted',
  })

  // A sold-out plant still has an offer, and still says the same.
  const soldOut = productJsonLd(meta({ ...birkin, availability: 'sold_out' }), birkin.snap)
  assert.ok(soldOut.offers.shippingDetails && soldOut.offers.hasMerchantReturnPolicy)
  // "Ask us" has no offer, but the brand is still there.
  assert.equal(productJsonLd(meta({ ...birkin, availability: 'ask' }), birkin.snap).brand.name, 'StomatalWorld')
})

test('the delivery days Google is told are the ones the Shipping Policy page states', async () => {
  const { NEAR, FAR } = await import('../frontend/src/lib/delivery.js')
  assert.deepEqual(SHIPPING.transit, [Math.min(NEAR.min, FAR.min), Math.max(NEAR.max, FAR.max)])
  const { INFO_PAGES } = await import('../frontend/src/data/pages.js')
  const shipping = JSON.stringify(INFO_PAGES.shipping)
  assert.match(shipping, new RegExp(`dispatch within ${SHIPPING.handling[1]} working days`))
})

// Google compares the markup with the page. "Free delivery" in the data and "quoted
// with your order" on the Shipping Policy would read as a misleading offer.
test('the pages say delivery is free, as the structured data does', async () => {
  const { INFO_PAGES } = await import('../frontend/src/data/pages.js')
  assert.ok(productJsonLd(meta(), birkin.snap).offers.shippingDetails.shippingRate.value === 0)
  assert.match(JSON.stringify(INFO_PAGES.shipping), /Delivery is free, anywhere in India/)

  const all = JSON.stringify(INFO_PAGES)
  for (const stale of [/delivery charge/i, /delivery is quoted/i, /costs? delivered to you/i]) {
    assert.doesNotMatch(all, stale)
  }
})

test('a plant with no price gets no price tags', () => {
  const page = injectMeta(BASE, meta({ ...birkin, price_minor: null }), birkin.snap)
  assert.ok(!page.includes('product:price'))
})

test('the sitemap lists the home page and every plant with its last change', () => {
  const xml = sitemapXml(
    [birkin, { slug: 'peace-lily', updated_at: '2026-11-12T08:00:00Z' }],
    SITE,
  )

  assert.match(xml, /^<\?xml version="1.0" encoding="UTF-8"\?>/)
  assert.match(xml, /<loc>https:\/\/shop\.example\/<\/loc><lastmod>2026-11-12<\/lastmod>/)
  assert.match(xml, /<loc>https:\/\/shop\.example\/philodendron-birkin\/<\/loc><lastmod>2026-11-10<\/lastmod>/)
  assert.match(xml, /<loc>https:\/\/shop\.example\/peace-lily\/<\/loc><lastmod>2026-11-12<\/lastmod>/)
  assert.equal((xml.match(/<url>/g) || []).length, 2 + 1 + INFO_PAGE_SLUGS.length)
})

test('the sitemap lists the shop’s own pages too, and dates none of them', () => {
  const xml = sitemapXml([birkin], SITE)

  for (const slug of INFO_PAGE_SLUGS) {
    assert.ok(xml.includes(`<url><loc>https://shop.example/${slug}/</loc></url>`), slug)
  }
})

// Amplify answers /peace-lily with a 301 to /peace-lily/ (the build writes a folder),
// and Google will not index an address that redirects. Search Console flagged the
// shop for exactly this in December 2026: every address we hand Google must be the
// one that answers 200.
test('every address in the sitemap, the canonical tags and the links ends with a slash', () => {
  const xml = sitemapXml([birkin], SITE)
  const locs = [...xml.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1])
  assert.ok(locs.length > 1)
  for (const loc of locs) assert.ok(loc.endsWith('/'), loc)

  const plantPage = injectMeta(BASE, meta(), birkin.snap)
  assert.ok(plantPage.includes(`<link rel="canonical" href="${SITE}/philodendron-birkin/" />`))
  assert.ok(plantPage.includes(`<meta property="og:url" content="${SITE}/philodendron-birkin/" />`))
  assert.ok(plantPage.includes(`"url":"${SITE}/philodendron-birkin/"`))

  const links = [...shopBodyHtml([birkin], SITE).matchAll(/href="([^"]+)"/g)].map((m) => m[1])
  for (const href of links) assert.ok(href.endsWith('/'), href)
})

test('an empty shop still gives a valid sitemap with the home page and the rest', () => {
  const xml = sitemapXml([], SITE)
  assert.equal((xml.match(/<url>/g) || []).length, 1 + INFO_PAGE_SLUGS.length)
  // Nothing here has a day it was last saved: no plants, and a policy never does.
  assert.ok(!xml.includes('<lastmod>'))
})

/* ---------------- an order's link preview ---------------- */

const shopList = [
  { ...birkin, slug: 'philodendron-birkin', price_minor: 44900, currency: 'INR', availability: 'in_stock', image: { url: 'https://img.example/birkin.webp', alt: 'A Birkin' } },
  { slug: 'neon-pothos', common_name: 'Neon Pothos', price_minor: 29900, currency: 'INR', availability: 'in_stock', image: { url: '/media/neon.webp' } },
  { slug: 'peace-lily', common_name: 'Peace Lily', price_minor: null, currency: 'INR', availability: 'in_stock', image: { url: 'https://img.example/lily.webp' } },
  { slug: 'gone-plant', common_name: 'Gone Plant', price_minor: 10000, currency: 'INR', availability: 'sold_out', image: { url: 'https://img.example/gone.webp' } },
]

test('an order link is read the same way the page reads it', () => {
  assert.deepEqual(parseOrder('philodendron-birkin.2,neon-pothos'), [
    { slug: 'philodendron-birkin', qty: 2 },
    { slug: 'neon-pothos', qty: 1 },
  ])
  assert.deepEqual(parseOrder('a-plant.2,a-plant.5,b-plant.0,c-plant.99,d-plant.x'), [
    { slug: 'a-plant', qty: 2 },
    { slug: 'b-plant', qty: 1 },
    { slug: 'c-plant', qty: 9 },
    { slug: 'd-plant', qty: 1 },
  ])
  assert.deepEqual(parseOrder('../etc/passwd,<script>,with space,a.b.c,'), [])
  assert.deepEqual(parseOrder(undefined), [])
  assert.equal(parseOrder(Array.from({ length: 40 }, (_, n) => `plant-${n}`).join(',')).length, 15)
})

test('the card says how many plants and what they come to, with the first plant’s photo', () => {
  const meta = orderMeta(parseOrder('philodendron-birkin.2,neon-pothos'), shopList, { siteUrl: SITE, apiUrl: API })

  assert.equal(meta.ogTitle, 'Plant order — 2 plants · ₹1,197')
  assert.equal(meta.image, 'https://img.example/birkin.webp')
  assert.equal(meta.imageAlt, 'A Birkin')
  assert.equal(meta.url, `${SITE}/order?p=philodendron-birkin.2,neon-pothos`)
  assert.ok(meta.description.startsWith('Philodendron Birkin × 2, Neon Pothos.'))
})

test('a plant with no price says the total is not all of it', () => {
  const meta = orderMeta(parseOrder('neon-pothos,peace-lily'), shopList, { siteUrl: SITE, apiUrl: API })
  assert.equal(meta.ogTitle, 'Plant order — 2 plants · ₹299 + more')
})

test('with no priced plant there is no total in the title', () => {
  assert.equal(orderMeta(parseOrder('peace-lily'), shopList).ogTitle, 'Plant order — 1 plant')
})

test('a plant that is sold out or gone is left out, as it is on the page', () => {
  const meta = orderMeta(parseOrder('gone-plant,neon-pothos,not-in-the-shop'), shopList, { siteUrl: SITE, apiUrl: API })

  assert.equal(meta.ogTitle, 'Plant order — 1 plant · ₹299')
  assert.ok(!meta.description.includes('Gone'))
  assert.equal(meta.image, `${API}/media/neon.webp`)
})

test('an order with nothing left in it still gives a plain card', () => {
  const meta = orderMeta(parseOrder('gone-plant'), shopList)
  assert.equal(meta.ogTitle, 'Plant order')
  assert.equal(meta.image, '')
})

test('a long order names the first four and counts the rest', () => {
  const many = Array.from({ length: 6 }, (_, n) => ({ ...shopList[1], slug: `p-${n}`, common_name: `Plant ${n}` }))
  const meta = orderMeta(parseOrder(many.map((p) => p.slug).join(',')), many)
  assert.ok(meta.description.startsWith('Plant 0, Plant 1, Plant 2, Plant 3 and 2 more.'))
})

test('the order’s tags replace the generic ones, and say not to list it', () => {
  const meta = orderMeta(parseOrder('philodendron-birkin.2,neon-pothos'), shopList, { siteUrl: SITE, apiUrl: API })
  const page = injectOrderMeta(BASE, meta)

  assert.equal((page.match(/<title>/g) || []).length, 1)
  assert.equal((page.match(/property="og:title"/g) || []).length, 1)
  assert.equal((page.match(/property="og:image"/g) || []).length, 1)
  assert.equal((page.match(/rel="canonical"/g) || []).length, 1)
  assert.ok(page.includes('<meta name="robots" content="noindex" />'))
  assert.ok(page.includes('content="Plant order — 2 plants · ₹1,197"'))
  assert.ok(page.includes('content="https://img.example/birkin.webp"'))
  assert.ok(!page.includes('Generic title'))
})

test('a plant name with quotes or tags cannot break the order’s card', () => {
  const odd = [{ ...shopList[1], slug: 'odd', common_name: '"><script>alert(1)</script>' }]
  const page = injectOrderMeta(BASE, orderMeta(parseOrder('odd'), odd))

  assert.ok(!page.includes('<script>alert'))
})

test('the address a request arrived on is used only if it looks like an address', () => {
  assert.equal(requestOrigin({ host: 'shop.example' }, 'https://fallback.example'), 'https://shop.example')
  assert.equal(
    requestOrigin({ 'x-forwarded-host': 'a.example, b.example', 'x-forwarded-proto': 'http' }),
    'http://a.example',
  )
  assert.equal(requestOrigin({ host: 'evil.example/../x' }, 'https://fallback.example'), 'https://fallback.example')
  assert.equal(requestOrigin({ host: 'shop.example', 'x-forwarded-proto': 'javascript' }, 'https://fb.example'), 'https://fb.example')
})

test('only crawlers are sent to the order card, and before the rule for plants', () => {
  const { rewrites } = JSON.parse(require('node:fs').readFileSync(`${__dirname}/../vercel.json`, 'utf8'))
  const order = rewrites.findIndex((rule) => rule.source === '/order')
  const plant = rewrites.findIndex((rule) => rule.source.startsWith('/:slug'))

  assert.ok(order >= 0 && plant >= 0)
  // "order" looks like any plant's address, so whichever comes first wins.
  assert.ok(order < plant)
  assert.equal(rewrites[order].destination, '/api/order')
  assert.equal(rewrites[order].has[0].value, rewrites[plant].has[0].value)

  const crawler = new RegExp(`^${rewrites[order].has[0].value}$`)
  assert.ok(crawler.test('WhatsApp/2.23.20.0 A'))
  assert.ok(!crawler.test('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) AppleWebKit/605.1.15 Safari/604.1'))
})

/* ---------------- the words a crawler gets, since the page draws itself ---------------- */

const { injectBody, plantBodyHtml, shopBodyHtml } = require('./share.js')

const fullBirkin = {
  ...birkin,
  price_note: 'with white decor pot',
  profile: {
    environment: 'Indoor',
    light: { label: 'Bright indirect light', note: 'No direct sun' },
  },
  deep_dive: [
    { icon: 'origin', title: 'Origin & Habit', body: 'A cultivated sport of Philodendron.' },
    { icon: 'water', title: 'Key Care Rule', body: 'Let the top inch dry out.' },
  ],
  related: [{ slug: 'neon-pothos', common_name: 'Neon Pothos' }],
}

test('the words keep the booting mark, so they stay hidden until the app draws', () => {
  const shell = BASE.replace('<div id="root"></div>', '<div id="root" class="booting"></div>')
  const page = injectBody(shell, plantBodyHtml(fullBirkin, SITE))

  assert.match(page, /<div id="root" class="booting">/)
  assert.ok(page.includes('<h1>Philodendron Birkin</h1>'))
  assert.ok(!page.includes('<div id="root" class="booting"></div>'))
})

test('the body a crawler gets is the page’s own words, not an empty div', () => {
  const page = injectBody(BASE, plantBodyHtml(fullBirkin, SITE))

  assert.ok(!page.includes('<div id="root"></div>'))
  assert.ok(page.includes('<h1>Philodendron Birkin</h1>'))
  assert.ok(page.includes('₹449'))
  assert.ok(page.includes('with white decor pot'))
  assert.ok(page.includes('A compact, self-heading Philodendron'))
  // Every Deep Dive point, in the order the page shows them.
  assert.ok(page.indexOf('Origin &amp; Habit') < page.indexOf('Key Care Rule'))
  assert.ok(page.includes('Let the top inch dry out.'))
  assert.ok(page.includes('Bright indirect light'))
})

test('a plant links on to the ones it suggests, so a crawler can walk the shop', () => {
  const body = plantBodyHtml(fullBirkin, SITE)

  assert.ok(body.includes(`<a href="${SITE}/neon-pothos/">Neon Pothos</a>`))
  assert.ok(body.includes(`<a href="${SITE}/">All plants at StomatalWorld</a>`))
})

test('the home page lists every plant, priced, sold out or on request', () => {
  const body = shopBodyHtml(shopList, SITE)

  for (const plant of shopList) {
    assert.ok(body.includes(`href="${SITE}/${plant.slug}/"`), `${plant.slug} is not linked`)
    assert.ok(body.includes(plant.common_name), `${plant.common_name} is missing`)
  }
  assert.ok(body.includes('₹449'))
  assert.ok(body.includes('Price on request'))
  assert.ok(body.includes('Sold out'))
  // A sold-out plant shows that it is, rather than a price it cannot be had at.
  assert.ok(!body.includes('₹100'))
})

test('a plant named with markup cannot write its own HTML into the page', () => {
  const nasty = { ...shopList[1], common_name: '<script>alert(1)</script>', scientific_name: '"><b>x' }
  const body = shopBodyHtml([nasty], SITE)

  assert.ok(!body.includes('<script>'))
  assert.ok(!body.includes('<b>'))
  assert.ok(body.includes('&lt;script&gt;'))
})

test('only crawlers are sent to the home card, and the rule is the bare address', () => {
  const { rewrites } = JSON.parse(require('node:fs').readFileSync(`${__dirname}/../vercel.json`, 'utf8'))
  const home = rewrites.findIndex((rule) => rule.source === '/')
  const everythingElse = rewrites.findIndex((rule) => rule.source === '/(.*)')

  assert.ok(home >= 0, 'the home page has no rule of its own')
  assert.equal(rewrites[home].destination, '/api/home')
  // "/:path*" and "/:slug(...)" both want a segment, so the front door needs its own.
  assert.ok(home < everythingElse)

  const crawler = new RegExp(`^${rewrites[home].has[0].value}$`)
  assert.ok(crawler.test('Googlebot/2.1 (+http://www.google.com/bot.html)'))
  assert.ok(!crawler.test('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) AppleWebKit/605.1.15 Safari/604.1'))
})

test('the old address redirects from its front door as well as its plant pages', () => {
  const { redirects } = JSON.parse(require('node:fs').readFileSync(`${__dirname}/../vercel.json`, 'utf8'))
  const old = 'stomatalworld.vercel.app'
  const sources = redirects.filter((rule) => rule.has[0].value === old).map((rule) => rule.source)

  // The bare "/" is the one a person types, and "/:path*" does not match it.
  assert.ok(sources.includes('/'), 'the old home page does not redirect')
  assert.ok(sources.includes('/:path*'), 'the old inner pages do not redirect')
  for (const rule of redirects) assert.equal(rule.permanent, true)
})

/* ---------------- the shop's own pages ---------------- */

const { injectPageMeta, pageBodyHtml, pageMeta } = require('./share.js')

const policy = {
  title: 'Return Policy',
  lede: 'If a plant arrives damaged, we put it right.',
  sections: [
    { paragraphs: ['Tell us within 48 hours of delivery.'] },
    {
      heading: 'What is not covered',
      list: ['A few yellow leaves.', 'Damage after delivery.'],
      paragraphs: ['Ask us first and we will tell you honestly.'],
    },
  ],
}

test('a page’s tags replace the generic ones and leave it free to be indexed', () => {
  const page = injectPageMeta(BASE, pageMeta(policy, 'returns', { siteUrl: SITE }))

  assert.equal((page.match(/<title>/g) || []).length, 1)
  assert.ok(page.includes('<title>Return Policy — StomatalWorld</title>'))
  assert.equal((page.match(/<meta name="description"/g) || []).length, 1)
  assert.ok(page.includes(`<link rel="canonical" href="${SITE}/returns/" />`))
  assert.ok(page.includes('<meta property="og:title" content="Return Policy" />'))
  // Unlike an order, a policy is a page a search should be able to find.
  assert.ok(!page.includes('noindex'))
  // It has no photo and is not a product.
  assert.ok(!page.includes('og:image'))
  assert.ok(!page.includes('product:price'))
})

test('the words a crawler gets are the page’s own, in the order the page draws them', () => {
  const page = injectBody(BASE, pageBodyHtml(policy, SITE))

  assert.ok(!page.includes('<div id="root"></div>'))
  assert.ok(page.includes('<h1>Return Policy</h1>'))
  assert.ok(page.includes('Tell us within 48 hours of delivery.'))
  assert.ok(page.includes('<h2>What is not covered</h2>'))
  assert.ok(page.includes('<li>A few yellow leaves.</li>'))
  // InfoPage.jsx draws a section's list before its paragraphs; so does this.
  assert.ok(page.indexOf('Damage after delivery.') < page.indexOf('Ask us first'))
  // And the way back to the shop, so a crawler can walk on from a policy.
  assert.ok(page.includes(`<a href="${SITE}/">StomatalWorld</a>`))
})

test('a page cannot write its own HTML into the page', () => {
  const nasty = {
    title: '<script>alert(1)</script>',
    lede: 'Quote "this" & <b>that</b>',
    sections: [{ heading: '<i>x</i>', list: ['<img src=x>'], paragraphs: ['<b>no</b>'] }],
  }
  const body = pageBodyHtml(nasty, SITE)

  assert.ok(!body.includes('<script>'))
  assert.ok(!body.includes('<img'))
  assert.ok(!body.includes('<b>'))
  assert.ok(body.includes('&lt;script&gt;'))
})

test('only crawlers go to the page card, and a person still gets the app', async () => {
  const { rewrites } = JSON.parse(require('node:fs').readFileSync(`${__dirname}/../vercel.json`, 'utf8'))
  const forPages = rewrites.filter((rule) => rule.source.startsWith('/:page('))
  const plant = rewrites.findIndex((rule) => rule.source.startsWith('/:slug'))

  assert.equal(forPages.length, 2, 'a crawler rule and a plain one')
  const [crawlerRule, plainRule] = forPages

  assert.equal(crawlerRule.destination, '/api/page?page=:page')
  assert.ok(crawlerRule.has, 'the crawler rule must be the one with the user-agent')
  // Without this, a policy would be read as a plant and answered with a 404.
  assert.equal(plainRule.destination, '/index.html')
  assert.ok(!plainRule.has)
  assert.ok(rewrites.indexOf(crawlerRule) < rewrites.indexOf(plainRule))
  assert.ok(rewrites.indexOf(plainRule) < plant)

  // Every page the site has, and nothing else, is named in both rules.
  for (const rule of forPages) {
    const named = rule.source.slice('/:page('.length, -1).split('|')
    assert.deepEqual(named.sort(), [...INFO_PAGE_SLUGS].sort())
  }
})

test('the pages named here are the pages the shop actually has', async () => {
  const { INFO_PAGES, FOOTER_LINKS, PROMISES } = await import('../frontend/src/data/pages.js')

  // The words and the reserved addresses are the same six pages. Useful Links
  // leaves support out, because the lifetime-support promise above already
  // points there.
  assert.deepEqual(Object.keys(INFO_PAGES).sort(), [...INFO_PAGE_SLUGS].sort())
  assert.deepEqual(
    FOOTER_LINKS.map((link) => link.to.slice(1, -1)).sort(),
    INFO_PAGE_SLUGS.filter((slug) => slug !== 'support').sort(),
  )
  assert.ok(PROMISES.some((promise) => promise.to === '/support/'))

  // And every one of them has to be refused as a plant's address, or the plant
  // with that slug would be unreachable behind its page.
  const reserved = require('node:fs').readFileSync(
    `${__dirname}/../backend/app/schemas/common.py`,
    'utf8',
  )
  for (const slug of INFO_PAGE_SLUGS) {
    assert.ok(reserved.includes(`"${slug}"`), `${slug} is not a reserved slug`)
  }
})

test('the account and saved pages are always the app, never a plant card, crawlers included', () => {
  const { rewrites } = JSON.parse(require('node:fs').readFileSync(`${__dirname}/../vercel.json`, 'utf8'))
  const plant = rewrites.findIndex((rule) => rule.source.startsWith('/:slug'))
  const top = rewrites.findIndex((rule) => rule.source === '/:area(login|account|saved|checkout|orders)')
  const below = rewrites.findIndex((rule) => rule.source === '/account/:path*')
  const orders = rewrites.findIndex((rule) => rule.source === '/orders/:path*')

  // Without these, a crawler asking for /account, /saved or /orders would be sent to the plant
  // preview function and answered as a missing plant.
  for (const index of [top, below, orders]) {
    assert.ok(index >= 0)
    assert.equal(rewrites[index].destination, '/index.html')
    assert.ok(!rewrites[index].has, 'for everyone, not only crawlers')
    assert.ok(index < plant, 'before the plant rule, which would otherwise win')
  }
})
