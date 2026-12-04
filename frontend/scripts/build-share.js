/**
 * Writes the pages a crawler can read, into the built site.
 *
 * Amplify serves files. It cannot look at a visitor and decide, the way Vercel
 * did, that WhatsApp should get a plant's photo and Google should get the
 * sitemap. So the build writes those pages itself, from the catalogue that was
 * just baked:
 *
 *   dist/index.html                 the shop, with every plant linked
 *   dist/<slug>/index.html          one plant, with its name, price and photo
 *   dist/<page>/index.html          About, support and the policies
 *   dist/sitemap.xml                the same addresses, for Google
 *   dist/<old-slug>/index.html      a plant that left, sending on to its
 *                                   replacement (RETIRED_SLUGS)
 *   dist/login/index.html           the app's own pages (APP_ROUTES), the plain
 *   dist/account/index.html         shell marked noindex, so they answer 200
 *   dist/saved/index.html           (login, account, saved, admin, order)
 *
 * Amplify sends an address with no file to index.html with a 404 (a "404
 * rewrite"), which is right for a plant that does not exist and wrong for
 * /login. So the app's top-level pages get files of their own; the shell is the
 * same app, which reads the address and draws the page. Deeper addresses such as
 * /account/addresses still come through the 404 rewrite: the customer gets the
 * page all the same, only the status says 404.
 *
 * A person opening one of them still gets the app: the file is the built page
 * with the words filled in, and the script replaces that text as it starts.
 * The words are the same ones the app draws. They are not a second page.
 */
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const require = createRequire(import.meta.url)
const {
  DEFAULT_SITE_URL,
  INFO_PAGE_SLUGS,
  injectBody,
  injectMeta,
  injectPageMeta,
  pageBodyHtml,
  pageMeta,
  plantBodyHtml,
  plantMeta,
  shopBodyHtml,
  sitemapXml,
} = require('../../server/share.js')

const HERE = dirname(fileURLToPath(import.meta.url))
const DIST = process.env.SHARE_OUT || join(HERE, '..', 'dist')
const SITE_URL = (process.env.SITE_URL || DEFAULT_SITE_URL).replace(/\/$/, '')

const readJson = async (path) => JSON.parse(await readFile(path, 'utf8'))

async function writePage(dir, html) {
  await mkdir(dir, { recursive: true })
  await writeFile(join(dir, 'index.html'), html, 'utf8')
}

/**
 * The app's pages that have no file of their own otherwise, as folders under
 * dist. Keep in step with the routes in src/App.jsx (and src/admin/AdminRoutes.jsx
 * for admin/login): build-share.test.js checks each one is a route there.
 *
 *   login, account     customer accounts (robots.txt keeps crawlers out too)
 *   checkout, orders   placing an order and the customer's orders (likewise)
 *   admin, admin/login the dashboard and its sign-in
 *   order              a customer's order, the link in their WhatsApp message
 */
export const APP_ROUTES = Object.freeze(['login', 'account', 'saved', 'checkout', 'orders', 'admin', 'admin/login', 'order'])

const NOINDEX = '<meta name="robots" content="noindex" />'

/**
 * Plants that left the shop, and the plant each old address now sends people to.
 *
 * Google had indexed these pages, and a QR label or a shared link may still point
 * at them. Amplify can only serve files, so each gets a page that moves the visitor
 * on at once: a zero-second refresh, which Google reads as a permanent redirect,
 * and a canonical naming the new page. Nothing is written when a plant with the old
 * slug is back in the shop, or when the plant it points to has gone too.
 *
 *   snake-plant-sansevieria   the one general "Snake Plant (Sansevieria)" listing,
 *                             replaced in November 2026 by seven named varieties;
 *                             Laurentii is the same species
 */
export const RETIRED_SLUGS = Object.freeze({
  'snake-plant-sansevieria': 'sansevieria-laurentii',
})

/** The page an old address serves: straight on to the new one. */
export function movedPage(to) {
  const href = to.replace(/&/g, '&amp;').replace(/"/g, '&quot;')
  return `<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <title>This plant has moved</title>
    <link rel="canonical" href="${href}" />
    <meta http-equiv="refresh" content="0; url=${href}" />
  </head>
  <body>
    <p>This plant has moved: <a href="${href}">${href}</a></p>
  </body>
</html>
`
}

/** Write the RETIRED_SLUGS pages. Returns the old slugs written. */
export async function writeRetired(distDir, plants, siteUrl = SITE_URL) {
  const live = new Set(plants.map((plant) => plant.slug))
  const written = []
  for (const [from, to] of Object.entries(RETIRED_SLUGS)) {
    if (live.has(from) || !live.has(to)) continue
    await writePage(join(distDir, from), movedPage(`${siteUrl}/${to}/`))
    written.push(from)
  }
  return written
}

/** The shell with a noindex tag: none of these pages belong in a search result. */
export function noindexShell(shell) {
  const page = shell.replace(/[ \t]*<meta\s+name="robots"[^>]*>\n?/gi, '')
  return page.replace(/([ \t]*)<\/head>/, (_, indent) => `${indent}  ${NOINDEX}\n${indent}</head>`)
}

/**
 * Write each of APP_ROUTES as an exact copy of the built app shell, plus noindex.
 * Runs whether or not there is a catalogue, and before bakeShare writes the
 * shop's plant list into dist/index.html: these pages are the plain app, with
 * nothing in #root. Returns the routes written.
 */
export async function writeAppRoutes(distDir = DIST) {
  const shell = await readFile(join(distDir, 'index.html'), 'utf8')
  if (!/<div id="root"( class="booting")?><\/div>/.test(shell)) {
    throw new Error('index.html already has the shop written into it; write the app routes first')
  }
  const page = noindexShell(shell)
  for (const route of APP_ROUTES) await writePage(join(distDir, ...route.split('/')), page)
  return [...APP_ROUTES]
}

/**
 * Fill `distDir` from a catalogue already written under `distDir/catalogue`.
 * Returns the number of plant pages written. Does nothing when the catalogue
 * was skipped, which is how the test build runs.
 */
export async function bakeShare(distDir = DIST, siteUrl = SITE_URL) {
  let plants
  try {
    plants = await readJson(join(distDir, 'catalogue', 'index.json'))
  } catch (error) {
    if (error.code === 'ENOENT') return 0
    throw error
  }
  if (!Array.isArray(plants)) throw new Error('catalogue/index.json is not a plant list')

  const shell = await readFile(join(distDir, 'index.html'), 'utf8')
  const pages = await readJson(join(distDir, 'catalogue', 'pages.json')).catch((error) => {
    if (error.code === 'ENOENT') return {}
    throw error
  })

  const details = []
  for (const summary of plants) {
    const full = await readJson(join(distDir, 'catalogue', 'plants', `${summary.slug}.json`)).catch(
      (error) => {
        if (error.code === 'ENOENT') return summary
        throw error
      },
    )
    details.push(full)
    const meta = plantMeta(full, { siteUrl })
    const page = injectBody(injectMeta(shell, meta, full.snap), plantBodyHtml(full, siteUrl))
    await writePage(join(distDir, full.slug), page)
  }

  for (const slug of INFO_PAGE_SLUGS) {
    const page = pages[slug]
    if (!page) continue
    const meta = pageMeta(page, slug, { siteUrl })
    const html = injectBody(injectPageMeta(shell, meta), pageBodyHtml(page, siteUrl))
    await writePage(join(distDir, slug), html)
  }

  await writeFile(join(distDir, 'index.html'), injectBody(shell, shopBodyHtml(plants, siteUrl)), 'utf8')
  await writeFile(join(distDir, 'sitemap.xml'), sitemapXml(plants, siteUrl), 'utf8')
  await writeRetired(distDir, plants, siteUrl)
  return details.length
}

/** Everything this script writes: the app's pages first, then the crawler pages. */
export async function buildShare(distDir = DIST, siteUrl = SITE_URL) {
  const routes = await writeAppRoutes(distDir)
  const plants = await bakeShare(distDir, siteUrl)
  return { routes, plants }
}

const isDirectRun = process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]

if (isDirectRun) {
  buildShare()
    .then(({ routes, plants }) => {
      console.log(`share: wrote the app pages ${routes.map((route) => `/${route}`).join(', ')}`)
      if (plants === 0) {
        console.log('share: skipped the catalogue (none); link previews stay generic')
        return
      }
      console.log(`share: wrote ${plants} plant pages, the shop pages and sitemap.xml`)
    })
    .catch((error) => {
      console.error(`\nshare: FAILED — ${error.message}`)
      process.exit(1)
    })
}
