'use strict'

/**
 * Reading the baked catalogue, and what happens when it is not there.
 *
 * These run against a real server on a loopback port rather than a stubbed
 * fetch, because what is being checked is the falling back — which address is
 * tried, in what order, and what is made of each answer.
 */

const test = require('node:test')
const assert = require('node:assert/strict')
const http = require('node:http')

const {
  firstJson,
  indexUrl,
  plantUrl,
  readPage,
  readPlant,
  readPlants,
  settingsUrl,
} = require('./catalogue.js')

/**
 * A server that answers from `routes` ({ path: [status, body] }) and remembers
 * every path it was asked for, in order.
 */
async function serving(routes) {
  const asked = []
  const server = http.createServer((req, res) => {
    asked.push(req.url)
    const [status, body] = routes[req.url] || [404, 'not found']
    res.writeHead(status, { 'content-type': 'application/json' })
    res.end(typeof body === 'string' ? body : JSON.stringify(body))
  })

  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  const origin = `http://127.0.0.1:${server.address().port}`

  return { origin, asked, stop: () => new Promise((done) => server.close(done)) }
}

/* ---------------- where things are ---------------- */

test('the addresses match what the build writes', () => {
  assert.equal(indexUrl('https://shop.example'), 'https://shop.example/catalogue/index.json')
  assert.equal(
    settingsUrl('https://shop.example'),
    'https://shop.example/catalogue/settings.json',
  )
  assert.equal(
    plantUrl('https://shop.example', 'peace-lily'),
    'https://shop.example/catalogue/plants/peace-lily.json',
  )
})

test('a plant address cannot climb out of the catalogue folder', () => {
  // The slug reaching here is already pattern-checked by the handler, but a
  // filename built from anything that came off the wire gets escaped anyway.
  assert.equal(
    plantUrl('https://shop.example', '../../etc/passwd'),
    'https://shop.example/catalogue/plants/..%2F..%2Fetc%2Fpasswd.json',
  )
})

/* ---------------- reading them ---------------- */

test('the first address that answers is the one used', async () => {
  const site = await serving({ '/first.json': [200, { from: 'first' }] })
  try {
    const { status, data } = await firstJson([
      `${site.origin}/first.json`,
      `${site.origin}/second.json`,
    ])

    assert.equal(status, 200)
    assert.deepEqual(data, { from: 'first' })
    // The second was never needed.
    assert.deepEqual(site.asked, ['/first.json'])
  } finally {
    await site.stop()
  }
})

test('a missing first address falls through to the second', async () => {
  const site = await serving({ '/second.json': [200, { from: 'second' }] })
  try {
    const { data } = await firstJson([
      `${site.origin}/missing.json`,
      `${site.origin}/second.json`,
    ])

    assert.deepEqual(data, { from: 'second' })
    assert.deepEqual(site.asked, ['/missing.json', '/second.json'])
  } finally {
    await site.stop()
  }
})

test('nothing answering comes back as no data, with the last status', async () => {
  const site = await serving({})
  try {
    const { status, data } = await firstJson([
      `${site.origin}/a.json`,
      `${site.origin}/b.json`,
    ])

    // Both 404ed, which is how a handler knows to serve its "no such plant" page
    // rather than a generic one.
    assert.equal(status, 404)
    assert.equal(data, null)
  } finally {
    await site.stop()
  }
})

test('an address that cannot be reached at all is not a 404', async () => {
  // Nothing is listening on this port, so there is no answer to read a status
  // from. A handler must not read that as "there is no such plant".
  const { status, data } = await firstJson(['http://127.0.0.1:1/nothing.json'])

  assert.equal(status, 0)
  assert.equal(data, null)
})

test('a body that is not JSON is treated as no answer, not an error', async () => {
  // A truncated or mangled file must not throw out of here: the handlers'
  // fallback is "serve the generic page", and they can only reach it if this
  // comes back empty-handed rather than exploding.
  const site = await serving({ '/broken.json': [200, 'this is not json'] })
  try {
    const { status, data } = await firstJson([
      `${site.origin}/broken.json`,
      `${site.origin}/also-missing.json`,
    ])

    assert.equal(data, null)
    assert.equal(status, 404, 'the mangled one is passed over and the next one tried')
  } finally {
    await site.stop()
  }
})

/* ---------------- what the handlers ask for ---------------- */

test('the plants come from the baked index, not the API', async () => {
  const site = await serving({ '/catalogue/index.json': [200, [{ slug: 'peace-lily' }]] })
  try {
    const { data } = await readPlants(site.origin, `${site.origin}/api-instead`)

    assert.deepEqual(data, [{ slug: 'peace-lily' }])
    assert.deepEqual(site.asked, ['/catalogue/index.json'])
  } finally {
    await site.stop()
  }
})

test('with nothing baked, the plants come from the API', async () => {
  const site = await serving({ '/api/v1/plants': [200, [{ slug: 'zz-plant' }]] })
  try {
    const { data } = await readPlants(site.origin, site.origin)

    assert.deepEqual(data, [{ slug: 'zz-plant' }])
    assert.deepEqual(site.asked, ['/catalogue/index.json', '/api/v1/plants'])
  } finally {
    await site.stop()
  }
})

test('one plant comes from its own baked file', async () => {
  const site = await serving({
    '/catalogue/plants/peace-lily.json': [200, { slug: 'peace-lily', snap: 'a lily' }],
  })
  try {
    const { data } = await readPlant(site.origin, `${site.origin}/api-instead`, 'peace-lily')

    assert.equal(data.snap, 'a lily')
    assert.deepEqual(site.asked, ['/catalogue/plants/peace-lily.json'])
  } finally {
    await site.stop()
  }
})

test('a plant in neither place is a 404, so the handler can say so', async () => {
  const site = await serving({})
  try {
    const { status, data } = await readPlant(site.origin, site.origin, 'no-such-plant')

    assert.equal(status, 404)
    assert.equal(data, null)
    assert.deepEqual(site.asked, [
      '/catalogue/plants/no-such-plant.json',
      '/api/v1/plants/no-such-plant',
    ])
  } finally {
    await site.stop()
  }
})

test('the page a crawler is given is the deployment’s own index.html', async () => {
  const site = await serving({ '/index.html': [200, '<!doctype html><title>Shop</title>'] })
  try {
    assert.match(await readPage(site.origin), /<title>Shop<\/title>/)
  } finally {
    await site.stop()
  }
})

test('a page that will not load is an error the handler can catch', async () => {
  const site = await serving({})
  try {
    await assert.rejects(() => readPage(site.origin), /index\.html answered 404/)
  } finally {
    await site.stop()
  }
})
