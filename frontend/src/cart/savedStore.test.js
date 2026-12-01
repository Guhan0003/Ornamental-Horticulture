// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { FULL, createSavedStore } from './savedStore.js'
import { savedBox } from './storage.js'
import { fakeLocks, fakeRemote, fakeSession, fakeStorage, plant, settle } from './testkit.js'

const lily = plant('peace-lily')
const zz = plant('zz-plant')

function setup({ storage = fakeStorage(), session = fakeSession(), remote = fakeRemote(), locks = null } = {}) {
  const store = createSavedStore({ box: savedBox(storage), session, loadRemote: async () => remote, locks })
  const slugs = () => store.getState().items.map((item) => item.slug)
  return { store, storage, session, remote, slugs, stored: () => savedBox(storage).read() }
}

test('a guest saves on the phone, newest first, and the heart toggles', () => {
  const { store, slugs, stored } = setup()

  store.toggle(lily)
  store.toggle(zz)
  assert.deepEqual(slugs(), ['zz-plant', 'peace-lily'])
  assert.deepEqual(stored(), ['zz-plant', 'peace-lily'])
  assert.ok(store.isSaved('peace-lily'))
  assert.equal(store.getState().message.text, 'Zz Plant saved.')

  store.toggle(lily)
  assert.deepEqual(stored(), ['zz-plant'])
  assert.equal(store.isSaved('peace-lily'), false)
})

test('a guest can save up to a hundred plants', () => {
  const { store } = setup({
    storage: fakeStorage({
      'stomatalworld.saved': JSON.stringify({ v: 1, slugs: Array.from({ length: 100 }, (_, n) => `p-${n}`) }),
    }),
  })
  store.save(lily)
  assert.equal(store.isSaved('peace-lily'), false)
  assert.equal(store.getState().message.text, FULL)
})

test('saved plants the shop no longer has are forgotten, but never on a failed load', () => {
  const { store, stored } = setup()
  store.save(lily)
  store.save(zz)
  store.prune([])
  assert.deepEqual(stored(), ['zz-plant', 'peace-lily'])
  store.prune([lily])
  assert.deepEqual(stored(), ['peace-lily'])
})

test('signing in merges the phone’s saved plants once, then forgets them on the phone', async () => {
  const { store, session, remote, slugs, stored } = setup()
  store.save(lily)
  store.save(zz)

  session.signIn()
  await settle()
  session.renew()
  await settle()

  assert.deepEqual(remote.calls, [['mergeSaved', ['zz-plant', 'peace-lily']]])
  assert.deepEqual(slugs(), ['zz-plant', 'peace-lily'])
  assert.deepEqual(stored(), [])
})

test('two tabs signing in at once merge once', async () => {
  const storage = fakeStorage()
  const locks = fakeLocks()
  const remote = fakeRemote()
  const first = setup({ storage, locks, remote })
  first.store.save(lily)
  const second = setup({ storage, locks, remote })

  first.session.signIn()
  second.session.signIn()
  await settle()
  await settle()

  assert.deepEqual(remote.calls.map(([name]) => name), ['mergeSaved', 'listSaved'])
  assert.deepEqual(second.slugs(), ['peace-lily'])
})

test('a failed merge keeps the phone’s saved plants', async () => {
  const { store, session, stored } = setup({
    remote: fakeRemote({
      mergeSaved: () => {
        throw new Error('down')
      },
    }),
  })
  store.save(lily)
  session.signIn()
  await settle()
  assert.deepEqual(stored(), ['peace-lily'])
  assert.equal(store.getState().message.tone, 'error')
})

test('signed in, the heart changes at once and is taken back if the server refuses', async () => {
  const remote = fakeRemote()
  const { store, session, slugs } = setup({ remote })
  session.signIn()
  await settle()

  store.toggle(lily)
  assert.deepEqual(slugs(), ['peace-lily'], 'optimistic')
  await settle()
  assert.deepEqual(remote.saved, ['peace-lily'])

  remote.unsavePlant = async () => {
    throw new Error('Could not reach the server. Check your connection and try again.')
  }
  store.toggle(lily)
  assert.equal(store.isSaved('peace-lily'), false, 'optimistic')
  await settle()
  assert.equal(store.isSaved('peace-lily'), true, 'taken back')
  assert.equal(
    store.getState().message.text,
    'Could not remove Peace Lily. Could not reach the server. Check your connection and try again.',
  )
})

test('signing out shows the phone’s list again, which is empty after a merge', async () => {
  const { store, session, slugs, stored } = setup()
  store.save(lily)
  session.signIn()
  await settle()
  session.signOut()

  assert.deepEqual(slugs(), [])
  assert.deepEqual(stored(), [], 'the account’s list is not copied to the phone')
})
