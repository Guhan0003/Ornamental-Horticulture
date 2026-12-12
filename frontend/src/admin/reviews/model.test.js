import test from 'node:test'
import assert from 'node:assert/strict'
import { appended, decidedText, decisions, listFor, moved, shownAs } from './model.js'

const labels = (status) => decisions(status).map((button) => button.label)

test('a review offers only what it could become', () => {
  assert.deepEqual(labels('pending'), ['Publish', 'Hide'])
  assert.deepEqual(labels('published'), ['Hide'])
  assert.deepEqual(labels('hidden'), ['Publish'])
})

test('who it shows as', () => {
  assert.equal(shownAs({ author_name: 'Asha', author_city: 'Chennai' }), 'Asha, Chennai')
  assert.equal(shownAs({ author_name: 'Asha', author_city: '' }), 'Asha')
  assert.equal(shownAs({ author_name: '', author_city: '' }), 'A customer')
})

test('what was done is said', () => {
  const review = { author_name: 'Asha', plant_name: 'Peace Lily', status: 'published' }
  assert.equal(decidedText(review), 'Published: Asha’s review of Peace Lily.')
  assert.equal(decidedText({ ...review, status: 'hidden' }), 'Hidden: Asha’s review of Peace Lily.')
})

test('the counts follow a decision', () => {
  const counts = { pending: 2, published: 0, hidden: 1 }
  assert.deepEqual(moved(counts, 'pending', 'published'), { pending: 1, published: 1, hidden: 1 })
  assert.deepEqual(moved({ ...counts, pending: 0 }, 'pending', 'hidden').pending, 0)
  assert.equal(moved(null, 'pending', 'hidden'), null)
})

test('a review that moved up the list is not shown twice', () => {
  assert.deepEqual(appended([{ id: 1 }, { id: 2 }], [{ id: 2 }, { id: 3 }]).map(({ id }) => id), [1, 2, 3])
})

test('an unknown list is the first', () => {
  assert.equal(listFor('nope').status, 'pending')
})
