import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  acceptedTypes,
  askWords,
  chooseFiles,
  fileType,
  isUnhappy,
  LATER_KEY,
  mediaHint,
  problem,
  putOff,
  readPutOff,
  reviewPath,
  submission,
  toAsk,
  videoTooLong,
} from './model.js'

const MB = 1024 * 1024
const LIMITS = {
  max_body: 2000,
  max_photos: 3,
  max_videos: 1,
  max_video_bytes: 50 * MB,
  max_video_seconds: 30,
  photo_types: ['image/jpeg', 'image/png', 'image/webp'],
  video_types: ['video/mp4', 'video/quicktime', 'video/webm'],
}
const photo = (name = 'a.jpg') => ({ name, type: 'image/jpeg', size: MB })
const video = (size = 5 * MB) => ({ name: 'v.mp4', type: 'video/mp4', size })
const kinds = ({ take }) => take.map((item) => item.kind)

/* ---------------- choosing files ---------------- */

test('photos and a video are taken', () => {
  const chosen = chooseFiles([photo(), video(), photo()], [], LIMITS)
  assert.deepEqual(kinds(chosen), ['photo', 'video', 'photo'])
  assert.deepEqual(chosen.notes, [])
})

test('no more than a review holds, counting what it already has', () => {
  const have = [{ kind: 'photo' }, { kind: 'photo' }, { kind: 'video' }]
  const chosen = chooseFiles([photo(), photo(), photo(), video()], have, LIMITS)
  assert.deepEqual(kinds(chosen), ['photo'])
  assert.deepEqual(chosen.notes, [
    'You can add 3 photos, so 2 were left out.',
    'You can add 1 video, so 1 was left out.',
  ])
})

test('a file that is neither is refused, and said so', () => {
  const chosen = chooseFiles([{ name: 'bill.pdf', type: 'application/pdf', size: 10 }, photo()], [], LIMITS)
  assert.deepEqual(kinds(chosen), ['photo'])
  assert.deepEqual(chosen.notes, ['1 file isn’t a photo or video we can use.'])
})

test('a video over the limit is refused before it is uploaded', () => {
  const chosen = chooseFiles([video(51 * MB)], [], LIMITS)
  assert.deepEqual(chosen.take, [])
  assert.deepEqual(chosen.notes, ['That video is too large. Choose one under 50 MB.'])
  assert.equal(chooseFiles([video(50 * MB)], [], LIMITS).take.length, 1)
})

test('with nowhere to keep files, none are taken', () => {
  const none = { ...LIMITS, max_photos: 0, max_videos: 0 }
  assert.deepEqual(chooseFiles([photo(), video()], [], none).take, [])
  assert.equal(mediaHint(none), '')
  assert.equal(acceptedTypes(none), '')
})

test('a file whose type the phone leaves out is known by its name', () => {
  assert.equal(fileType({ name: 'IMG_1.MOV', type: '' }), 'video/quicktime')
  assert.equal(fileType({ name: 'a.jpeg', type: '' }), 'image/jpeg')
  assert.equal(fileType({ name: 'a.m4v', type: 'video/x-m4v' }), 'video/mp4')
  assert.equal(fileType({ name: 'notes', type: '' }), '')
})

test('a video too long is refused; one the phone cannot time is let through', () => {
  assert.equal(videoTooLong(30.3, LIMITS), false)
  assert.equal(videoTooLong(31, LIMITS), true)
  assert.equal(videoTooLong(null, LIMITS), false)
})

test('the hint says what may be added', () => {
  assert.equal(mediaHint(LIMITS), 'Up to 3 photos and a video of up to 30 seconds.')
  assert.equal(mediaHint({ ...LIMITS, max_videos: 0, max_photos: 1 }), 'Up to 1 photo.')
})

/* ---------------- posting ---------------- */

const draft = (fields) => ({ rating: 5, body: '', items: [], ...fields })

test('only the stars are needed', () => {
  assert.equal(problem(draft(), LIMITS), null)
  assert.equal(problem(draft({ rating: 0, body: 'Lovely' }), LIMITS).field, 'rating')
  assert.equal(problem(draft({ body: 'x'.repeat(2001) }), LIMITS).field, 'body')
})

test('it waits for what is still uploading, and not for what failed', () => {
  assert.equal(problem(draft({ items: [{ status: 'uploading' }] }), LIMITS).field, 'media')
  assert.equal(problem(draft({ items: [{ status: 'failed' }, { status: 'ready' }] }), LIMITS), null)
})

test('what is sent: the files that arrived, in the order shown', () => {
  const items = [
    { id: 'b', status: 'ready' },
    { status: 'failed' },
    { id: 'a', status: 'ready' },
  ]
  assert.deepEqual(submission(draft({ rating: 4, body: '  Nice. ', items })), {
    rating: 4,
    body: 'Nice.',
    media: ['b', 'a'],
  })
})

test('one or two stars is unhappy', () => {
  assert.deepEqual([0, 1, 2, 3, 5].map(isUnhappy), [false, true, true, false, false])
})

/* ---------------- the notice ---------------- */

const NOW = Date.parse('2026-12-11T12:00:00Z')
const plant = (fields) => ({
  plant_slug: 'peace-lily',
  plant_name: 'Peace Lily',
  order_id: 'o1',
  delivered_at: '2026-12-11T06:00:00+00:00',
  rating: null,
  ...fields,
})

test('it asks about plants just delivered and not rated', () => {
  assert.equal(toAsk([plant()], [], NOW).length, 1)
  assert.equal(toAsk([plant({ rating: 4 })], [], NOW).length, 0)
  assert.equal(toAsk([plant({ delivered_at: '2026-10-01T06:00:00Z' })], [], NOW).length, 0)
  assert.equal(toAsk([plant({ delivered_at: null })], [], NOW).length, 0)
  // A local database leaves out the zone, which is UTC.
  assert.equal(toAsk([plant({ delivered_at: '2026-12-11T06:00:00' })], [], NOW).length, 1)
})

test('not now is remembered, for those plants only', () => {
  const kept = new Map()
  const storage = { getItem: (key) => kept.get(key) ?? null, setItem: (key, value) => kept.set(key, value) }
  const later = putOff(storage, [plant()])
  assert.deepEqual(readPutOff(storage), later)
  assert.equal(toAsk([plant()], later, NOW).length, 0)
  // Another plant arrives, or the same one again in another order.
  assert.equal(toAsk([plant(), plant({ order_id: 'o2' })], later, NOW).length, 1)
})

test('a phone that keeps nothing, or nonsense, is asked again', () => {
  assert.deepEqual(readPutOff(null), [])
  for (const junk of ['{', '"x"', '[1,null]']) assert.deepEqual(readPutOff({ getItem: () => junk }), [])
  const refuses = { getItem: () => null, setItem: () => { throw new Error('full') } }
  assert.equal(putOff(refuses, [plant()]).length, 1)
  assert.equal(LATER_KEY.startsWith('stomatalworld.'), true)
})

test('one plant goes straight to its form, several to their order', () => {
  assert.deepEqual(askWords([plant()]), {
    title: 'How is your Peace Lily?',
    button: 'Rate it',
    to: '/orders/o1/review/peace-lily',
  })
  assert.equal(askWords([plant({ order_id: 'new' }), plant()]).to, '/orders/new')
  assert.equal(reviewPath('a/b', 'x'), '/orders/a%2Fb/review/x')
})

/* ---------------- the hosts ---------------- */

test('both hosts let the page preview a photo and play a video, and say the same', () => {
  const rules = ['customHttp.yml', 'vercel.json'].map((file) => {
    const text = readFileSync(new URL(`../../../${file}`, import.meta.url), 'utf8')
    return ['img-src', 'media-src'].map((name) => text.match(new RegExp(`${name} ([^;]*);`))?.[1] ?? '')
  })
  for (const [img, media] of rules) {
    assert.ok(img.split(' ').includes('blob:'), img)
    assert.ok(media.split(' ').includes('blob:'), media)
    assert.ok(media.includes('.s3.ap-south-1.amazonaws.com'), media)
  }
  assert.deepEqual(rules[0], rules[1])
})
