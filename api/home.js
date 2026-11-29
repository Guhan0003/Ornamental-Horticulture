'use strict'

/**
 * The home page, for Google and other crawlers that do not run JavaScript.
 *
 * The site draws itself in the browser, so the HTML it serves is an empty div.
 * A person never notices; a crawler sees a page with nothing on it, and has to
 * come back later to render it before it can read anything. This is the page
 * that answers a search for the shop's own name, so that delay is the one that
 * matters most.
 *
 * vercel.json sends only crawlers here — the rule is `/` on its own, because the
 * rule for plants wants a path with something in it and never matches the front
 * door. Everyone else gets the ordinary page from the CDN with nothing in the
 * way.
 *
 * This takes that same page and writes the shop into it: every plant, its price
 * and a link to its own page. Those links are also how a crawler walks from the
 * front door to all of the plants, rather than trusting the sitemap alone.
 */

const {
  DEFAULT_API_URL,
  DEFAULT_SITE_URL,
  injectBody,
  requestOrigin,
  shopBodyHtml,
} = require('../server/share.js')
const { readPage, readPlants } = require('../server/catalogue.js')

const API_URL = (process.env.API_URL || DEFAULT_API_URL).replace(/\/$/, '')
const SITE_URL = (process.env.SITE_URL || DEFAULT_SITE_URL).replace(/\/$/, '')

module.exports = async function handler(req, res) {
  res.setHeader('Content-Type', 'text/html; charset=utf-8')

  const origin = requestOrigin(req.headers, SITE_URL)

  let html
  try {
    html = await readPage(origin)
  } catch (error) {
    console.error('home: could not read the page', error)
    res.status(502).send('This page could not be loaded. Please try again.')
    return
  }

  const { data: plants } = await readPlants(origin, API_URL)
  if (!plants) {
    // The page's own tags still describe the shop, and a browser would fill the
    // rest in, so this costs the crawler the plant list and nothing more.
    console.error('home: could not read the plants')
    res.status(200).send(html)
    return
  }

  res.status(200).send(injectBody(html, shopBodyHtml(plants, SITE_URL)))
}
