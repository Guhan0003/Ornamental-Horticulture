'use strict'

/**
 * /sitemap.xml: the home page and every plant, so Google can find them all.
 *
 * Built from the plant list each time (and kept by the CDN for an hour), so a
 * plant added in the dashboard shows up here without a new deploy.
 */

const {
  DEFAULT_API_URL,
  DEFAULT_SITE_URL,
  requestOrigin,
  sitemapXml,
} = require('../server/share.js')
const { readPlants } = require('../server/catalogue.js')

const API_URL = (process.env.API_URL || DEFAULT_API_URL).replace(/\/$/, '')
const SITE_URL = (process.env.SITE_URL || DEFAULT_SITE_URL).replace(/\/$/, '')

module.exports = async function handler(req, res) {
  const { data: plants } = await readPlants(requestOrigin(req.headers, SITE_URL), API_URL)

  if (!plants) {
    console.error('sitemap: could not read the plants')
    // 503 tells a crawler to come back later, rather than to believe the shop is empty.
    res.setHeader('Retry-After', '600')
    res.status(503).send('The sitemap is not available right now.')
    return
  }

  res.setHeader('Content-Type', 'application/xml; charset=utf-8')
  res.setHeader('Cache-Control', 'public, s-maxage=3600, stale-while-revalidate=86400')
  res.status(200).send(sitemapXml(plants, SITE_URL))
}
