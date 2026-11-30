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
import { join } from 'node:path'
import { bakeShare } from './build-share.js'

const SHELL = `<!doctype html>
<html><head>
<title>StomatalWorld — Live plants, ready to take home</title>
<meta name="description" content="generic" />
<meta property="og:title" content="generic" />
<meta property="og:image" content="https://www.stomatalworld.app/og-image.png" />
</head>
<body><div id="root"></div></body></html>`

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
    assert.match(xml, /<loc>https:\/\/www\.stomatalworld\.app\/peace-lily<\/loc>/)
    assert.match(xml, /<loc>https:\/\/www\.stomatalworld\.app\/about<\/loc>/)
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
