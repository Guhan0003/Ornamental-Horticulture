/**
 * Baking the catalogue.
 *
 * This script is what stands between the dashboard and what a customer sees. If
 * it writes the wrong thing the shop is wrong, and if it writes nothing while
 * still succeeding the shop silently freezes at the last good build — so the
 * failures matter here as much as the successes.
 *
 * It is run as a real process against a real server on a loopback port, because
 * that is how it runs on Vercel, and because its exit code is the whole
 * mechanism: a non-zero exit fails the deploy and leaves the live shop alone.
 */
import test from 'node:test'
import assert from 'node:assert/strict'
import http from 'node:http'
import { execFile } from 'node:child_process'
import { mkdtemp, readFile, readdir, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { INFO_PAGES } from '../src/data/pages.js'

// Every page the shop has. server/share.test.js is where this list is held to
// the addresses the routes, the footer and the server all agree on.
const INFO_PAGE_SLUGS = Object.keys(INFO_PAGES).sort()

const SCRIPT = join(dirname(fileURLToPath(import.meta.url)), 'build-catalogue.js')

const PLANT = (slug) => ({
  slug,
  common_name: slug.replace(/-/g, ' '),
  price_minor: 39900,
  currency: 'INR',
  availability: 'in_stock',
  image: { url: 'https://img.example/x.webp', alt: '', placeholder: '', background: '' },
  snap: 'a plant',
  deep_dive: [{ icon: 'sparkle', title: 't', body: 'b' }],
})

/** An API that answers from `routes`, remembering what was asked. */
async function api(routes) {
  const asked = []
  const server = http.createServer((req, res) => {
    asked.push(req.url)
    const answer = routes[req.url.split('?')[0]]
    if (!answer) {
      res.writeHead(404, { 'content-type': 'application/json' })
      res.end('{"detail":"not found"}')
      return
    }
    res.writeHead(200, { 'content-type': 'application/json' })
    res.end(JSON.stringify(typeof answer === 'function' ? answer() : answer))
  })

  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  return {
    url: `http://127.0.0.1:${server.address().port}`,
    asked,
    stop: () => new Promise((done) => server.close(done)),
  }
}

/** Run the script. Resolves with { code, out } whether it succeeded or not. */
function run(env) {
  return new Promise((resolve) => {
    execFile(
      process.execPath,
      [SCRIPT],
      { env: { ...process.env, ...env } },
      (error, stdout, stderr) => {
        resolve({ code: error ? error.code : 0, out: `${stdout}${stderr}` })
      },
    )
  })
}

async function inATempFolder(work) {
  const out = await mkdtemp(join(tmpdir(), 'catalogue-'))
  try {
    return await work(out)
  } finally {
    await rm(out, { recursive: true, force: true })
  }
}

const readJson = async (path) => JSON.parse(await readFile(path, 'utf8'))

/* ---------------- what it writes ---------------- */

test('it writes an index, the settings, the shop’s pages and a file per plant', async () => {
  const shop = await api({
    '/api/v1/plants': [PLANT('peace-lily'), PLANT('zz-plant')],
    '/api/v1/plants/peace-lily': PLANT('peace-lily'),
    '/api/v1/plants/zz-plant': PLANT('zz-plant'),
    '/api/v1/settings': { whatsapp: '+91 86087 05789' },
  })

  try {
    await inATempFolder(async (out) => {
      const { code } = await run({ VITE_API_URL: shop.url, CATALOGUE_OUT: out })
      assert.equal(code, 0)

      assert.deepEqual(
        (await readdir(out)).sort(),
        ['index.json', 'pages.json', 'plants', 'settings.json'],
      )
      assert.deepEqual(
        (await readdir(join(out, 'plants'))).sort(),
        ['peace-lily.json', 'zz-plant.json'],
      )

      // The shop's own pages come from the code, not the API, and are written
      // out whole so api/page.js can give a crawler the words a visitor sees.
      const pages = await readJson(join(out, 'pages.json'))
      assert.deepEqual(Object.keys(pages).sort(), INFO_PAGE_SLUGS)
      assert.ok(pages.returns.sections.length > 0)

      // The same JSON the API gave, at the same shape, so the shop's own client
      // can read a file where it used to read an address.
      const index = await readJson(join(out, 'index.json'))
      assert.deepEqual(index.map((plant) => plant.slug), ['peace-lily', 'zz-plant'])
      assert.equal((await readJson(join(out, 'plants', 'peace-lily.json'))).snap, 'a plant')
      assert.equal(
        (await readJson(join(out, 'settings.json'))).whatsapp,
        '+91 86087 05789',
      )
    })
  } finally {
    await shop.stop()
  }
})

test('it asks for fresh copies, never what the CDN kept', async () => {
  // Baking a copy from a minute ago would defeat the point of baking at all.
  const shop = await api({
    '/api/v1/plants': [PLANT('peace-lily')],
    '/api/v1/plants/peace-lily': PLANT('peace-lily'),
    '/api/v1/settings': {},
  })

  try {
    await inATempFolder(async (out) => {
      await run({ VITE_API_URL: shop.url, CATALOGUE_OUT: out })
      for (const path of shop.asked) {
        assert.match(path, /[?&]fresh=1/, path)
      }
    })
  } finally {
    await shop.stop()
  }
})

test('it does not count itself as somebody looking at the plants', async () => {
  // Otherwise every deploy would add a view to every plant's scan count.
  let agent
  const server = http.createServer((req, res) => {
    agent = req.headers['user-agent']
    res.writeHead(200, { 'content-type': 'application/json' })
    res.end('[]')
  })
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))

  try {
    await inATempFolder(async (out) => {
      await run({
        VITE_API_URL: `http://127.0.0.1:${server.address().port}`,
        CATALOGUE_OUT: out,
      })
      assert.match(agent, /bot/i)
    })
  } finally {
    await new Promise((done) => server.close(done))
  }
})

test('a plant taken out of the shop leaves no file behind', async () => {
  const shop = await api({
    '/api/v1/plants': [PLANT('peace-lily')],
    '/api/v1/plants/peace-lily': PLANT('peace-lily'),
    '/api/v1/settings': {},
  })

  try {
    await inATempFolder(async (out) => {
      // A build from when the shop had another plant.
      await run({ VITE_API_URL: shop.url, CATALOGUE_OUT: out })
      const { writeFile } = await import('node:fs/promises')
      await writeFile(join(out, 'plants', 'deleted-plant.json'), '{}', 'utf8')

      await run({ VITE_API_URL: shop.url, CATALOGUE_OUT: out })

      // Still there, and an old link would have found it.
      assert.deepEqual(await readdir(join(out, 'plants')), ['peace-lily.json'])
    })
  } finally {
    await shop.stop()
  }
})

/* ---------------- when it must refuse ---------------- */

test('an empty shop fails the build rather than going out empty', async () => {
  // Vercel keeps the previous deployment when a build fails, so this is the
  // difference between "the shop stays as it was" and "the shop has no plants".
  const shop = await api({ '/api/v1/plants': [], '/api/v1/settings': {} })

  try {
    await inATempFolder(async (out) => {
      const { code, out: said } = await run({ VITE_API_URL: shop.url, CATALOGUE_OUT: out })

      assert.notEqual(code, 0)
      assert.match(said, /empty/)
      assert.deepEqual(await readdir(out), [], 'nothing should have been written')
    })
  } finally {
    await shop.stop()
  }
})

test('an API that will not answer fails the build', async () => {
  await inATempFolder(async (out) => {
    const { code } = await run({
      VITE_API_URL: 'http://127.0.0.1:1',
      CATALOGUE_OUT: out,
    })
    assert.notEqual(code, 0)
  })
})

test('a sleeping API fails the build rather than baking half a shop', async () => {
  const shop = await api({
    '/api/v1/plants': [PLANT('peace-lily'), PLANT('zz-plant')],
    // zz-plant is missing: the API went away part-way through.
    '/api/v1/plants/peace-lily': PLANT('peace-lily'),
    '/api/v1/settings': {},
  })

  try {
    await inATempFolder(async (out) => {
      const { code } = await run({ VITE_API_URL: shop.url, CATALOGUE_OUT: out })

      assert.notEqual(code, 0)
      assert.deepEqual(await readdir(out), [], 'a half-read shop must not be written')
    })
  } finally {
    await shop.stop()
  }
})

test('an address that is not a plant address stops the build', async () => {
  // A slug becomes a filename, so anything odd must not be written at all.
  const shop = await api({
    '/api/v1/plants': [{ ...PLANT('x'), slug: '../../etc/passwd' }],
    '/api/v1/settings': {},
  })

  try {
    await inATempFolder(async (out) => {
      const { code, out: said } = await run({ VITE_API_URL: shop.url, CATALOGUE_OUT: out })

      assert.notEqual(code, 0)
      assert.match(said, /not plant addresses/)
    })
  } finally {
    await shop.stop()
  }
})

test('it can be skipped, for building without an API', async () => {
  await inATempFolder(async (out) => {
    const { code, out: said } = await run({
      SKIP_CATALOGUE: '1',
      VITE_API_URL: 'http://127.0.0.1:1',
      CATALOGUE_OUT: out,
    })

    assert.equal(code, 0)
    assert.match(said, /skipped/)
  })
})
