'use strict'

/**
 * A plant's page, for WhatsApp, Google and other link readers.
 *
 * vercel.json sends only those crawlers here. Everyone else — every person
 * scanning a label — gets the ordinary page straight from the CDN, with no
 * function in the way.
 *
 * This takes that same page, looks the plant up, and writes its name, price,
 * description and photo into the <head>. The app still loads from it exactly
 * as before; the crawler just gets something to read before it does.
 */

const {
  DEFAULT_API_URL,
  DEFAULT_SITE_URL,
  injectBody,
  injectMeta,
  plantBodyHtml,
  plantMeta,
  requestOrigin,
} = require('../server/share.js')
const { readPage, readPlant } = require('../server/catalogue.js')

const API_URL = (process.env.API_URL || DEFAULT_API_URL).replace(/\/$/, '')
const SITE_URL = (process.env.SITE_URL || DEFAULT_SITE_URL).replace(/\/$/, '')

const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/

module.exports = async function handler(req, res) {
  const slug = String((req.query && req.query.slug) || '').toLowerCase()
  res.setHeader('Content-Type', 'text/html; charset=utf-8')

  const origin = requestOrigin(req.headers, SITE_URL)

  let html
  try {
    html = await readPage(origin)
  } catch (error) {
    console.error('share: could not read the page', error)
    res.status(502).send('This page could not be loaded. Please try again.')
    return
  }

  // Not the shape of a plant's address (/admin, say): the app decides what to show.
  if (!SLUG.test(slug)) {
    res.status(404).send(html)
    return
  }

  const { status, data: plant } = await readPlant(origin, API_URL, slug)

  if (status === 404) {
    res.status(404).send(html)
    return
  }
  if (!plant) {
    // A generic preview is better than none, so a missing file or a sleeping
    // API still gets the crawler the page.
    console.error('share: could not read the plant', slug)
    res.status(200).send(html)
    return
  }

  const meta = plantMeta(plant, { siteUrl: SITE_URL, apiUrl: API_URL })
  // The tags say what the page is; the body says what it actually reads, so a
  // crawler that runs no JavaScript gets the plant itself and not an empty div.
  const page = injectMeta(html, meta, plant.snap)
  res.status(200).send(injectBody(page, plantBodyHtml(plant, SITE_URL)))
}
