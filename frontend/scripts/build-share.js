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
  return details.length
}

const isDirectRun = process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]

if (isDirectRun) {
  bakeShare()
    .then((count) => {
      if (count === 0) {
        console.log('share: skipped (no catalogue); link previews stay generic')
        return
      }
      console.log(`share: wrote ${count} plant pages, the shop pages and sitemap.xml`)
    })
    .catch((error) => {
      console.error(`\nshare: FAILED — ${error.message}`)
      process.exit(1)
    })
}
