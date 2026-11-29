/**
 * Bakes the shop's catalogue into the build, as plain files.
 *
 * WHY
 * ---
 * The shop used to ask the API for its plants on every visit. That API is a
 * serverless function in Sydney which sleeps after a few quiet minutes and was
 * measured at up to 11 seconds to wake, so its answers were kept at the CDN for
 * a minute and then handed out stale for an hour while it woke in the
 * background. The cost of that was a customer being shown — and quoted on
 * WhatsApp — a price that had been changed up to an hour earlier.
 *
 * So the catalogue stops being something fetched at all. It is written here, at
 * build time, as files that ship with the site. A visitor reads a file from the
 * CDN next to them: no server, no database, no waking up, and nothing that can
 * be out of date, because the only way the files change is a new build.
 *
 * What makes that honest is the other half, in the API: every save in the
 * dashboard asks Vercel to rebuild (backend/app/services/rebuild.py), so an
 * edit is live in about ninety seconds. Bounded and predictable, in place of
 * "up to an hour, depending on when somebody last looked".
 *
 * SHAPE
 * -----
 * The files are the same JSON the API returned, at the same shape, one per
 * address the shop used to ask for:
 *
 *   public/catalogue/index.json           what GET /plants gave
 *   public/catalogue/settings.json        what GET /settings gave
 *   public/catalogue/plants/<slug>.json   what GET /plants/<slug> gave
 *
 * One file per plant, not one big one, because a QR scan opens a single plant
 * and has no use for the other fifty-eight. The home page reads the index, a
 * plant's page reads its own file, and nothing downloads what it will not show.
 *
 * Keeping the shapes identical is what makes this a small change: the shop's
 * API client (src/lib/api.js) swaps a URL and nothing downstream knows.
 *
 * FAILURE
 * -------
 * If the catalogue cannot be fetched, this exits non-zero and the build fails.
 * That is deliberate: Vercel keeps the previous deployment live when a build
 * fails, so a sleeping API means "the shop stays as it was", never "the shop
 * goes out empty". Set SKIP_CATALOGUE=1 to build without it, which is what
 * local development does — the shop then falls back to asking the API live.
 */
import { mkdir, rm, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { INFO_PAGES } from '../src/data/pages.js'

const HERE = dirname(fileURLToPath(import.meta.url))

// Vite copies everything under public/ into the build as it stands, so writing
// here is all it takes to ship them. CATALOGUE_OUT is for the tests.
const OUT = process.env.CATALOGUE_OUT || join(HERE, '..', 'public', 'catalogue')

const API_URL = (process.env.VITE_API_URL || 'https://stomatalworld-api.vercel.app').replace(
  /\/$/,
  '',
)

// The API does not count a visit from anything that looks like a crawler, and a
// build is not a person looking at a plant. Without this, every deploy would add
// a view to every plant.
const USER_AGENT = 'StomatalWorld-build-bot/1.0'

// The first request wakes the function, so it gets room; the rest are warm.
const WAKE_TIMEOUT = 30_000
const TIMEOUT = 15_000

// Enough to keep the API busy without opening sixty connections to one sleepy
// serverless function.
const AT_A_TIME = 8

const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/

async function get(path, { timeout = TIMEOUT } = {}) {
  const response = await fetch(`${API_URL}/api/v1${path}`, {
    headers: { accept: 'application/json', 'user-agent': USER_AGENT },
    signal: AbortSignal.timeout(timeout),
  })
  if (!response.ok) throw new Error(`GET ${path} answered ${response.status}`)
  return response.json()
}

/** Run `work` over `items`, a few at a time, keeping the results in order. */
async function inBatches(items, work) {
  const done = []
  for (let at = 0; at < items.length; at += AT_A_TIME) {
    done.push(...(await Promise.all(items.slice(at, at + AT_A_TIME).map(work))))
  }
  return done
}

const write = async (path, data) => {
  await mkdir(dirname(path), { recursive: true })
  await writeFile(path, JSON.stringify(data), 'utf8')
}

/**
 * The shop's own pages — About, Lifetime Support and the policies — as one file.
 *
 * These are not in the API and never change between builds; they are the words
 * in src/data/pages.js, which the site itself draws. They are baked for one
 * reader only: api/page.js, which writes them into the HTML for a crawler that
 * runs no JavaScript. Baking them is what keeps that crawler's copy and the
 * page a visitor sees the same words, out of one source, with nothing to
 * remember to update twice.
 *
 * It needs no API, so it also runs when the rest of the baking is skipped.
 */
const bakePages = () => write(join(OUT, 'pages.json'), INFO_PAGES)

async function main() {
  if (process.env.SKIP_CATALOGUE === '1') {
    await bakePages()
    console.log('catalogue: skipped (SKIP_CATALOGUE=1); the shop will ask the API live')
    return
  }

  console.log(`catalogue: reading from ${API_URL}`)

  // `fresh=1` skips the CDN. A build must bake what was last saved, not a copy
  // from a minute ago — the whole point of baking it is that it is not stale.
  const plants = await get('/plants?fresh=1', { timeout: WAKE_TIMEOUT })
  if (!Array.isArray(plants) || plants.length === 0) {
    throw new Error(`the plant list came back ${Array.isArray(plants) ? 'empty' : 'malformed'}`)
  }

  const slugs = plants.map((plant) => plant.slug)
  const wrong = slugs.filter((slug) => !SLUG.test(slug))
  if (wrong.length > 0) {
    // A slug becomes a filename below, so anything odd stops the build rather
    // than writing outside the folder.
    throw new Error(`these are not plant addresses: ${wrong.join(', ')}`)
  }

  const details = await inBatches(slugs, (slug) => get(`/plants/${slug}?fresh=1`))

  // The settings are the shop's phone numbers and Instagram. Nothing saved yet
  // is a real answer — the site has its own built in — so this one may be empty.
  const settings = await get('/settings?fresh=1')

  // Written fresh each time, so a plant deleted in the dashboard leaves no file
  // behind to be found by an old link.
  await rm(OUT, { recursive: true, force: true })

  await write(join(OUT, 'index.json'), plants)
  await write(join(OUT, 'settings.json'), settings)
  await bakePages()
  await Promise.all(
    details.map((plant) => write(join(OUT, 'plants', `${plant.slug}.json`), plant)),
  )

  console.log(
    `catalogue: baked ${plants.length} plants, the shop's contact details and ` +
      `${Object.keys(INFO_PAGES).length} pages`,
  )
}

main().catch((error) => {
  console.error(`\ncatalogue: FAILED — ${error.message}`)
  console.error(
    'The build is stopping, so the deployment that is live now stays live.\n' +
      'If the API is asleep rather than broken, retry the deploy.\n' +
      'To build without a catalogue (local development), set SKIP_CATALOGUE=1.\n',
  )
  process.exit(1)
})
