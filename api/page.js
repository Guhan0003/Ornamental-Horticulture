'use strict'

/**
 * One of the shop's own pages — About, Lifetime Support or a policy — for
 * Google and other crawlers that do not run JavaScript.
 *
 * Same job as api/home.js and api/plant.js, and for the same reason: the site
 * draws itself in the browser, so the HTML it serves is an empty div. These
 * pages are the ones a customer reads before deciding to trust a shop, and the
 * ones a search for "stomatalworld return policy" should find, so they are
 * worth more than a blank page to a crawler that will not come back to render.
 *
 * The words come out of catalogue/pages.json, which the build writes from the
 * very file the site itself draws these pages from
 * (frontend/src/data/pages.js). So a crawler and a visitor are given the same
 * words out of one source — which is the honest arrangement, and the only one
 * that is not cloaking.
 *
 * vercel.json sends only crawlers here. Everyone else gets index.html from the
 * CDN, with no function in the way.
 */

const {
  DEFAULT_SITE_URL,
  INFO_PAGE_SLUGS,
  injectBody,
  injectPageMeta,
  pageBodyHtml,
  pageMeta,
  requestOrigin,
} = require('../server/share.js')
const { readPage, readPages } = require('../server/catalogue.js')

const SITE_URL = (process.env.SITE_URL || DEFAULT_SITE_URL).replace(/\/$/, '')

module.exports = async function handler(req, res) {
  const slug = String((req.query && req.query.page) || '').toLowerCase()
  res.setHeader('Content-Type', 'text/html; charset=utf-8')

  const origin = requestOrigin(req.headers, SITE_URL)

  let html
  try {
    html = await readPage(origin)
  } catch (error) {
    console.error('page: could not read the page', error)
    res.status(502).send('This page could not be loaded. Please try again.')
    return
  }

  // Only the addresses the site actually has. The rewrite already names them,
  // so this is the second lock rather than the first.
  if (!INFO_PAGE_SLUGS.includes(slug)) {
    res.status(404).send(html)
    return
  }

  const { data: pages } = await readPages(origin)
  const page = pages && pages[slug]

  if (!page) {
    // A build that shipped without the file, or one page missing from it. The
    // app still draws the page in a browser, so this costs the crawler the
    // words and nothing else — and must not cost anyone a 404.
    console.error('page: could not read the words of', slug)
    res.status(200).send(html)
    return
  }

  const meta = pageMeta(page, slug, { siteUrl: SITE_URL })
  res.status(200).send(injectBody(injectPageMeta(html, meta), pageBodyHtml(page, SITE_URL)))
}
