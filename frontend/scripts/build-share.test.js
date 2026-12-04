/**
 * The pages written for WhatsApp and Google.
 *
 * A plant link has to carry that plant's name, price and photo in the HTML
 * itself, because the reader does not run the app. The sitemap has to name
 * every plant, because that is how Google is told they exist.
 */
import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp, readFile, rm, writeFile, mkdir } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { matchRoutes } from 'react-router-dom'
import {
  APP_ROUTES,
  RETIRED_SLUGS,
  bakeShare,
  buildShare,
  noindexShell,
  writeAppRoutes,
  writeRetired,
} from './build-share.js'

const SHELL = `<!doctype html>
<html><head>
<title>StomatalWorld — Live plants, ready to take home</title>
<meta name="description" content="generic" />
<meta property="og:title" content="generic" />
<meta property="og:image" content="https://www.stomatalworld.app/og-image.png" />
</head>
<body><div id="root" class="booting"></div></body></html>`

const PLANT = {
  slug: 'peace-lily',
  common_name: 'Peace Lily',
  scientific_name: 'Spathiphyllum wallisii',
  snap: 'Glossy leaves and white flowers.',
  price_minor: 39900,
  currency: 'INR',
  availability: 'in_stock',
  price_note: 'with white decor pot',
  image: { url: 'https://img.example/peace.webp', alt: 'A peace lily' },
  updated_at: '2026-11-30T09:19:07.991116Z',
  deep_dive: [],
  related: [],
}

async function fixture() {
  const dir = await mkdtemp(join(tmpdir(), 'share-'))
  await mkdir(join(dir, 'catalogue', 'plants'), { recursive: true })
  await writeFile(join(dir, 'index.html'), SHELL, 'utf8')
  await writeFile(join(dir, 'catalogue', 'index.json'), JSON.stringify([PLANT]), 'utf8')
  await writeFile(join(dir, 'catalogue', 'plants', 'peace-lily.json'), JSON.stringify(PLANT), 'utf8')
  await writeFile(
    join(dir, 'catalogue', 'pages.json'),
    JSON.stringify({
      about: { title: 'About Us', lede: 'A small plant shop.', sections: [] },
    }),
    'utf8',
  )
  return dir
}

test('a plant page carries its own title, price and photo', async () => {
  const dir = await fixture()
  try {
    assert.equal(await bakeShare(dir, 'https://www.stomatalworld.app'), 1)
    const page = await readFile(join(dir, 'peace-lily', 'index.html'), 'utf8')
    assert.match(page, /og:title" content="Peace Lily — ₹399"/)
    assert.match(page, /og:image" content="https:\/\/img\.example\/peace\.webp"/)
    assert.match(page, /<h1>Peace Lily<\/h1>/)
    assert.doesNotMatch(page, /og-image\.png/)
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})

test('the sitemap names the shop, the plant and the pages that exist', async () => {
  const dir = await fixture()
  try {
    await bakeShare(dir, 'https://www.stomatalworld.app')
    const xml = await readFile(join(dir, 'sitemap.xml'), 'utf8')
    assert.match(xml, /<loc>https:\/\/www\.stomatalworld\.app\/<\/loc>/)
    assert.match(xml, /<loc>https:\/\/www\.stomatalworld\.app\/peace-lily\/<\/loc>/)
    assert.match(xml, /<loc>https:\/\/www\.stomatalworld\.app\/about\/<\/loc>/)
    const about = await readFile(join(dir, 'about', 'index.html'), 'utf8')
    assert.match(about, /og:title" content="About Us"/)
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})

test('a build with no catalogue leaves the page alone', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'share-'))
  try {
    await writeFile(join(dir, 'index.html'), SHELL, 'utf8')
    assert.equal(await bakeShare(dir), 0)
    assert.equal(await readFile(join(dir, 'index.html'), 'utf8'), SHELL)
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})

/* ---------------- the app's own pages ---------------- */

const NOINDEX = '<meta name="robots" content="noindex" />'

async function readRoute(dir, route) {
  return readFile(join(dir, ...route.split('/'), 'index.html'), 'utf8')
}

test('the app pages are written, as the plain shell marked noindex, beside a catalogue', async () => {
  const dir = await fixture()
  try {
    const { routes, plants } = await buildShare(dir, 'https://www.stomatalworld.app')
    assert.equal(plants, 1)
    assert.deepEqual(routes, [...APP_ROUTES])
    for (const route of ['login', 'account', 'admin', ...APP_ROUTES]) {
      const page = await readRoute(dir, route)
      assert.equal(page, noindexShell(SHELL), route)
      assert.ok(page.includes(NOINDEX), route)
      // The plain app: nothing written into #root, no plant list.
      assert.match(page, /<div id="root" class="booting"><\/div>/, route)
      assert.doesNotMatch(page, /Peace Lily/, route)
    }
    // The shop still gets its plant list, and no noindex.
    const shop = await readFile(join(dir, 'index.html'), 'utf8')
    assert.match(shop, /Peace Lily/)
    assert.doesNotMatch(shop, /noindex/)
    // Nor do the pages meant for Google.
    assert.doesNotMatch(await readFile(join(dir, 'peace-lily', 'index.html'), 'utf8'), /noindex/)
    assert.doesNotMatch(await readFile(join(dir, 'about', 'index.html'), 'utf8'), /noindex/)
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})

test('the app pages are written when the catalogue is skipped, and the shop page is left alone', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'share-'))
  try {
    await writeFile(join(dir, 'index.html'), SHELL, 'utf8')
    const { routes, plants } = await buildShare(dir)
    assert.equal(plants, 0)
    assert.deepEqual(routes, [...APP_ROUTES])
    for (const route of APP_ROUTES) {
      const page = await readRoute(dir, route)
      assert.equal(page, noindexShell(SHELL), route)
      assert.ok(page.includes(NOINDEX), route)
    }
    assert.equal(await readFile(join(dir, 'index.html'), 'utf8'), SHELL)
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})

test('noindex is the only change to the shell, and is never doubled', () => {
  const page = noindexShell(SHELL)
  assert.equal(page.replace(`  ${NOINDEX}\n`, ''), SHELL)
  assert.equal(noindexShell(page), page)
  assert.equal(page.match(/name="robots"/g).length, 1)
})

test('the app pages are never copied from a shop page with the plant list in it', async () => {
  const dir = await fixture()
  try {
    await bakeShare(dir, 'https://www.stomatalworld.app')
    await assert.rejects(writeAppRoutes(dir), /write the app routes first/)
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})

/* ---------------- and the app answers at each of them ---------------- */

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..', 'src')
const routePaths = async (file) =>
  [...(await readFile(join(SRC, file), 'utf8')).matchAll(/<Route\s+path="([^"]+)"/g)].map((m) => m[1])

test('each app page is a route in App.jsx, with or without the slash the host adds', async () => {
  const top = (await routePaths('App.jsx')).map((path) => ({ path }))
  const admin = await routePaths('admin/AdminRoutes.jsx')
  for (const route of APP_ROUTES) {
    for (const address of [`/${route}`, `/${route}/`]) {
      const matched = matchRoutes(top, address)
      assert.ok(matched, address)
      const path = matched[0].route.path
      // Not mistaken for a plant called "login", nor sent to Not found.
      assert.ok(path !== '/:slug' && path !== '*', `${address} matched ${path}`)
      if (path.endsWith('/*')) {
        const rest = matched[0].params['*'].replace(/\/$/, '')
        if (rest) assert.ok(admin.includes(rest), `${address}: no "${rest}" route inside ${path}`)
      }
    }
  }
})

test('checkout and the customer’s orders answer 200 as app pages, marked noindex', () => {
  for (const route of ['checkout', 'orders']) assert.ok(APP_ROUTES.includes(route), route)
})

// Search Console, December 2026: one "Not found (404)", the old general snake plant.
test('a plant that left the shop sends its old address on to its replacement', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'share-'))
  try {
    const plants = [{ slug: 'sansevieria-laurentii' }, { slug: 'peace-lily' }]
    assert.deepEqual(await writeRetired(dir, plants, 'https://www.stomatalworld.app'), [
      'snake-plant-sansevieria',
    ])
    const page = await readFile(join(dir, 'snake-plant-sansevieria', 'index.html'), 'utf8')
    const to = 'https://www.stomatalworld.app/sansevieria-laurentii/'
    assert.ok(page.includes(`<meta http-equiv="refresh" content="0; url=${to}" />`))
    assert.ok(page.includes(`<link rel="canonical" href="${to}" />`))
    assert.ok(!/noindex/.test(page))
    // No script: the shop's Content-Security-Policy would block an inline one.
    assert.ok(!/<script/i.test(page))
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})

test('nothing is written when the old plant is back, or its replacement has gone', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'share-'))
  try {
    const [from, to] = Object.entries(RETIRED_SLUGS)[0]
    assert.deepEqual(await writeRetired(dir, [{ slug: from }, { slug: to }]), [])
    assert.deepEqual(await writeRetired(dir, [{ slug: 'peace-lily' }]), [])
    await assert.rejects(readFile(join(dir, from, 'index.html')), { code: 'ENOENT' })
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})
