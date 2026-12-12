// Run with `npm test`. The customer's review calls.
import assert from 'node:assert/strict'
import { beforeEach, test } from 'node:test'
import * as account from '../account/accountApi.js'
import * as session from '../account/session.js'
import * as reviews from './reviewsApi.js'

const store = new Map()
globalThis.localStorage = {
  getItem: (key) => (store.has(key) ? store.get(key) : null),
  setItem: (key, value) => store.set(key, String(value)),
  removeItem: (key) => store.delete(key),
}

let calls = []
globalThis.fetch = async (url, init = {}) => {
  calls.push({ path: new URL(String(url)).pathname, ...init })
  return new Response(init.method === 'DELETE' ? null : '{}', { status: init.method === 'DELETE' ? 204 : 200 })
}

beforeEach(() => {
  calls = []
  session.resetForTests()
  account.resetForTests()
  session.setSignedIn({ access_token: 'tok', user: { public_id: 'p1', name: 'Asha' } })
})

test('a review is posted as the customer', async () => {
  await reviews.submitReview('peace-lily', { rating: 5, body: 'Lovely', media: ['a'] })
  const [call] = calls
  assert.equal(call.path, '/api/v1/account/reviews/plants/peace-lily')
  assert.equal(call.method, 'PUT')
  assert.equal(call.headers.Authorization, 'Bearer tok')
  assert.equal(call.headers['Content-Type'], 'application/json')
  assert.deepEqual(JSON.parse(call.body), { rating: 5, body: 'Lovely', media: ['a'] })
})

test('a photo goes as a form, whose type the browser writes', async () => {
  await reviews.addPhoto('peace-lily', new File(['x'], 'plant.jpg', { type: 'image/jpeg' }))
  const [call] = calls
  assert.equal(call.path, '/api/v1/account/reviews/plants/peace-lily/photos')
  assert.ok(call.body instanceof FormData)
  assert.equal(call.body.get('file').name, 'plant.jpg')
  // Set by hand, it would leave out the boundary and the server could not read it.
  assert.equal(call.headers['Content-Type'], undefined)
})

test('a video asks where to go, and says when it is there', async () => {
  await reviews.startVideo('peace-lily', 'video/mp4', 42)
  await reviews.finishVideo('v1')
  await reviews.discardUpload('v1')
  assert.deepEqual(calls.map(({ method, path }) => [method, path]), [
    ['POST', '/api/v1/account/reviews/plants/peace-lily/videos'],
    ['POST', '/api/v1/account/reviews/uploads/v1/done'],
    ['DELETE', '/api/v1/account/reviews/uploads/v1'],
  ])
  assert.deepEqual(JSON.parse(calls[0].body), { content_type: 'video/mp4', size_bytes: 42 })
})
