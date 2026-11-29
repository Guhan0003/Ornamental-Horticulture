'use strict'

/**
 * Reading the catalogue, for the four functions in api/ that answer crawlers.
 *
 * The shop's plants are baked into the site at build time
 * (frontend/scripts/build-catalogue.js) rather than fetched from the API. These
 * functions read the same baked files, from the deployment they are themselves
 * running in, so a link preview and the page it links to can never describe
 * different prices — they came out of the same build.
 *
 * It also means a WhatsApp preview never waits for the API in Sydney to wake up.
 * The API is still tried if a file is missing, so nothing breaks while the
 * baking is being set up, or if a build ever ships without it.
 *
 * share.js next door is kept free of anything that touches the network, so that
 * all of it can be tested. This is the half that does, and it is the only place
 * in api/ that fetches, so the handlers are left as little more than "read this,
 * write it into the page".
 */

const CATALOGUE = '/catalogue'

// "bot" is in the name on purpose: the API does not count a visit from anything
// that looks like a crawler, and these are. Without it every link preview would
// add a view to a plant's scan count.
const USER_AGENT = 'StomatalWorld-share-bot/1.0'
const TIMEOUT = 8000

/* ---------------- where things are ---------------- */

const indexUrl = (origin) => `${origin}${CATALOGUE}/index.json`
const settingsUrl = (origin) => `${origin}${CATALOGUE}/settings.json`
const pagesUrl = (origin) => `${origin}${CATALOGUE}/pages.json`
const plantUrl = (origin, slug) =>
  `${origin}${CATALOGUE}/plants/${encodeURIComponent(slug)}.json`

/* ---------------- reading them ---------------- */

/**
 * The first of these addresses that answers with JSON.
 *
 * `{ status, data }`. `data` is null if none of them did, and `status` is then
 * the last answer's — so a caller can tell "there is no such plant" (404) from
 * "nothing would answer" (0 or a 5xx), which are different pages to serve.
 */
async function firstJson(urls, { timeout = TIMEOUT } = {}) {
  let last = { status: 0, data: null }

  for (const url of urls) {
    try {
      const response = await fetch(url, {
        headers: { accept: 'application/json', 'user-agent': USER_AGENT },
        signal: AbortSignal.timeout(timeout),
      })
      if (response.ok) return { status: response.status, data: await response.json() }
      last = { status: response.status, data: null }
    } catch {
      // Unreachable or too slow. Try the next one.
      last = { status: 0, data: null }
    }
  }

  return last
}

/** Every plant, as the home page and the order page need them. */
const readPlants = (origin, apiUrl) =>
  firstJson([indexUrl(origin), `${apiUrl}/api/v1/plants`])

/** One plant, in full. 404 means there is no plant at that address. */
const readPlant = (origin, apiUrl, slug) =>
  firstJson([plantUrl(origin, slug), `${apiUrl}/api/v1/plants/${encodeURIComponent(slug)}`])

/**
 * The shop's own pages, by address. These live only in the build — the API has
 * never heard of them — so there is nowhere else to fall back to, and a build
 * that shipped without them simply leaves the crawler the page it already had.
 */
const readPages = (origin) => firstJson([pagesUrl(origin)])

/**
 * The page a browser would have been given, which the handlers then write into.
 *
 * Read from the deployment the handler is running in, so it is the same HTML the
 * CDN is serving everyone else.
 */
async function readPage(origin) {
  const response = await fetch(`${origin}/index.html`, {
    headers: { 'user-agent': USER_AGENT },
    signal: AbortSignal.timeout(TIMEOUT),
  })
  if (!response.ok) throw new Error(`index.html answered ${response.status}`)
  return response.text()
}

module.exports = {
  CATALOGUE,
  TIMEOUT,
  USER_AGENT,
  firstJson,
  indexUrl,
  pagesUrl,
  plantUrl,
  readPage,
  readPages,
  readPlant,
  readPlants,
  settingsUrl,
}
